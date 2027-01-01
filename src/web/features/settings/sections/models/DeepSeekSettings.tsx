"use client";

import { useEffect, useState } from "react";
import { apiFetch } from "@/shared/api/client";

const url = "/api/question-notebook/practice/deepseek";

export default function DeepSeekSettings() {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [configured, setConfigured] = useState<boolean>();
  const [model, setModel] = useState("");
  const [notice, setNotice] = useState("");
  useEffect(() => {
    let active = true;
    apiFetch(url, { cache: "no-store" }).then(async response => {
      if (!response.ok) throw new Error();
      const data = await response.json();
      if (active) {
        setConfigured(data.configured);
        setModel(data.model);
      }
    }).catch(() => { if (active) setNotice("无法读取状态，请检查本机服务。"); });
    return () => { active = false; };
  }, []);

  async function save(next: string) {
    if (busy) return;
    setBusy(true);
    setNotice("");
    try {
      if (location.origin !== "http://127.0.0.1:3783") throw new Error();
      const response = await fetch(url, {
        mode: "same-origin", credentials: "omit", redirect: "error", cache: "no-store",
        method: "PUT",
        headers: { "Content-Type": "application/json", "X-StudyPilot": "local-key" },
        body: JSON.stringify({ key: next }),
      });
      if (response.status !== 204) {
        setNotice(response.status === 400 ? "请检查 API Key 格式。" : "保存失败，请从本机地址打开并重试。");
        return;
      }
      setKey("");
      setConfigured(Boolean(next));
      setNotice(next ? "已保存在本机。保存不会发起付费请求，首次提问时验证。" : "密钥已从本机移除。");
    } catch {
      setNotice("无法连接本机服务，请重试。");
    } finally {
      setBusy(false);
    }
  }

  return (
    <section className="max-w-xl space-y-4 text-sm">
      <h2 className="text-xl font-semibold">DeepSeek {model && <span className="text-sm font-normal">· {model}</span>}</h2>
      <p>答疑、知识点识别和长期记忆整理使用同一把密钥，费用由你的 DeepSeek 账户承担。</p>
      <p>开启专栏记忆后，每轮主问答完成后识别知识点。每科累计 4 轮自动整理一次，可在聊天框上方关闭。</p>
      <form className="space-y-3" onSubmit={event => { event.preventDefault(); if (key.trim()) void save(key.trim()); }}>
        <label className="block font-medium" htmlFor="study-key">DeepSeek API Key</label>
        <input id="study-key" type="password" maxLength={256} value={key} autoComplete="off" spellCheck={false}
          placeholder={configured ? "已配置，输入新密钥可替换" : "粘贴你自己的 sk-…"}
          onChange={event => setKey(event.currentTarget.value)}
          className="w-full rounded-lg border bg-transparent px-3 py-2" />
        <div className="flex items-center gap-4">
          <button type="submit" disabled={busy || !key.trim()} className="rounded-lg bg-[var(--foreground)] px-4 py-2 text-[var(--background)] disabled:opacity-50">保存密钥</button>
          {configured && <button type="button" disabled={busy} className="underline" onClick={() => {
            if (window.confirm("移除本机密钥？重新填写之前将无法调用模型。")) void save("");
          }}>移除密钥</button>}
          <a href="https://platform.deepseek.com/api_keys" rel="noreferrer" target="_blank" className="underline">获取 API Key</a>
        </div>
      </form>
      <p className="text-[var(--muted-foreground)]">密钥由当前 Windows 账户加密保存在本机。已保存的密钥不会回显，请勿在聊天或记忆中填写。</p>
      {notice && <p role="status">{notice}</p>}
    </section>
  );
}
