"""Offline course scope, interruption and memory checks."""
from pathlib import Path
import json
import tempfile
import unittest
from unittest.mock import patch, Mock


class ReaderTests(unittest.TestCase):
    def setUp(self):
        from deeptutor.services.session.turns import study_context as sc
        from deeptutor.services.material_access import Material

        self.sc = sc
        self.ref = Material("示例.pdf", "a"*64, "示例课件")
        self.scope = dict(kb_name=self.ref.kb, source_path=self.ref.filename, source_hash=self.ref.sha256)
        self.payload = {"kb_document_scope": self.scope, "knowledge_bases": [self.ref.kb]}
        self.verify = Mock(return_value=True)
        self.documents = ({self.ref: Path("示例.pdf")}, self.verify, {"kb_document_scope": self.scope})
        self.pages = [("第一章" if i < 100 else "第二章") + "\n示例\n正文" + str(i) + "结束"
                      for i in range(1,121)]
        grants = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve() / "courses.json"
        self.enterContext(patch.object(sc, "GRANTS", grants))
        self.assertFalse(sc._approved(self.ref))
        grants.write_text(json.dumps([[self.ref.kb, self.ref.filename, self.ref.sha256]]), "utf8")
        self.assertTrue(sc._approved(self.ref))
        self.assertFalse(sc._approved(Material(self.ref.filename, "b"*64, self.ref.kb)))
        self.enterContext(patch.object(sc, "collect_documents", return_value=self.documents))
        self.enterContext(patch.object(sc, "_pages", return_value=self.pages))
        self.enterContext(patch.object(sc, "_search", side_effect=AssertionError("不应以追问重新检索")))

    def test_course_scope(self):
        for question in ("从第二章讲到末尾", "不用一页一页的介绍", "从第100页开始", "后面的呢？"):
            _, index, isolated, reader = self.sc.course(self.payload, question)
            self.assertIn("100–120 第二章", index)
            self.assertNotIn("正文100", index)
            self.assertFalse(isolated or reader.numbers)
            reader.bind(index)
            text = reader.read({"start_page":100, "end_page":120})
            self.assertEqual(reader.numbers,set(range(100,121)))
            self.assertIn("正文120结束",text)
            self.assertNotIn("正文99结束",text)
        self.assertIsNone(self.sc.course({}, "随便问")[3])
        with patch.object(self.sc, "resolve_reader_selection", return_value=("选定文字",None,None)):
            payload = dict(self.payload,kb_document_scope=dict(self.scope,selection={"kind":"text"}))
            _, text, isolated, reader = self.sc.course(payload,"解释这句")
            self.assertTrue(isolated)
            self.assertIsNone(reader)
            self.assertNotIn("第二章",text)

    def test_history_and_interruptions(self):
        def question(i, text):
            return dict(id=i,role="user",content=text,metadata={"study_deepseek":True})
        branch = [question(1,"另一份文件"),question(2,"从第二章开始"),
                  question(3,"不要逐页讲"),dict(id=4,role="assistant",content="长"*5000),
                  question(5,"继续")]
        history = self.sc.transcript(branch,{"2","3","5"},6000,course_chat=True)
        self.assertNotIn("另一份文件",history)
        self.assertIn("从第二章开始",history)
        self.assertIn("不要逐页讲",history)
        short = self.sc.transcript(branch,{"2","3","5"},90,course_chat=True)
        self.assertIn("从第二章开始",short)
        self.assertIn("继续",short)

    def test_no_whole_document_or_version_change(self):
        _, index, _, reader = self.sc.course(self.payload,"讲解")
        reader.bind(index)
        reader.read({"start_page":1, "end_page":99})
        tail = reader.read({"start_page":100, "end_page":120})
        self.assertIn("节选",tail)
        self.assertNotIn("正文120结束",tail)
        for args in ({"start_page":True,"end_page":1},{"start_page":2,"end_page":1},
                     {"start_page":1,"end_page":121},{"start_page":1,"end_page":3,"path":"其他"}):
            with self.assertRaises(ValueError):
                reader.read(args)
        self.verify.return_value = False
        with self.assertRaises(self.sc.MaterialDenied):
            reader.read({"start_page":100,"end_page":100})
        with patch.object(self.sc,"_approved",return_value=False), self.assertRaises(RuntimeError):
            self.sc.course(self.payload,"强制读取")


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    async def test_memory_backlog(self):
        from deeptutor.services.practice import study_memory as memory
        from deeptutor.services.session.turns import deepseek_study
        import sqlite3
        from contextlib import closing
        with tempfile.TemporaryDirectory() as tmp, patch.object(memory,"_location",return_value=(Path(tmp),"模拟")):
            db = Path(tmp)/"history.db"
            args = (db, "demo", None, None)
            with closing(sqlite3.connect(db)) as c:
                c.executescript("""
                    CREATE TABLE sessions(id,deleted_at,preferences_json);
                    CREATE TABLE messages(id INTEGER PRIMARY KEY,session_id,parent_message_id,role,metadata_json,content);
                    CREATE TABLE turns(assistant_message_id,session_id,status);
                    CREATE TABLE question_memory(message_id,mark);
                    CREATE TABLE question_memory_preferences(workspace,enabled,after_id);
                    CREATE TABLE subject_recall(workspace,enabled);
                    INSERT INTO subject_recall VALUES('demo',1);
                    INSERT INTO sessions VALUES('s',NULL,'{"workspace_id":"demo"}');
                    INSERT INTO question_memory VALUES(1,'test');
                """)
                for idx in range(1,21):
                    c.execute("INSERT INTO messages VALUES(?,?,?,?,?,?)",
                              (idx,'s',idx-1,'user' if idx%2 else 'assistant',
                               '{"study_memory":true,"study_deepseek":true}',str(idx)))
                c.commit()
            self.assertEqual(memory.view(db,'demo',progress=True)['pending'],9)
            with patch.object(deepseek_study,'answer',return_value='格式错误') as model:
                await memory._maintain(args)
                self.assertEqual(model.await_count,1)
                self.assertEqual(memory.view(db,'demo',progress=True)['pending'],9)
                self.assertIsNone(memory._batch(*args))
            (Path(tmp)/'记忆进度.json').write_text('{}','utf8')
            saved = memory.EMPTY + '模拟学习记录'
            with patch.object(deepseek_study,'answer',side_effect=[saved,"KEEP"]) as model:
                await memory._maintain(args)
                self.assertEqual(model.await_count,2)
                self.assertIn(saved,model.await_args.args[0])
                self.assertEqual(memory.view(db,'demo',progress=True)['pending'],1)
                self.assertEqual(memory.view(db,'demo')['markdown'],saved)


if __name__=="__main__":
    unittest.main()
