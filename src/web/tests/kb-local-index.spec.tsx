import React from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import CreateKbModal from "@/components/knowledge/CreateKbModal";
import KbIndexVersionsSection from "@/components/knowledge/KbIndexVersionsSection";
import KbDocumentsSection from "@/components/knowledge/KbDocumentsSection";
import {
  createKnowledgeBase,
  uploadKnowledgeBaseFiles,
  reindexKnowledgeBase,
} from "@/features/knowledge/api/client";
import {
  DEFAULT_UPLOAD_POLICY,
  type KnowledgeBase,
} from "@/lib/knowledge-helpers";

const fixture = vi.hoisted(() => ({
  models: vi.fn(),
  request: vi.fn(),
  t: (key: string) => key,
}));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: fixture.t }) }));
vi.mock("@/lib/api", () => ({
  apiFetch: fixture.request,
  apiUrl: (url: string) => url,
}));
vi.mock("@/hooks/useLLMOptions", () => ({
  useLLMOptions: () => ({ options: [], loading: false, refresh: null }),
}));
vi.mock("@/features/knowledge/api/engines", async (original) => ({
  ...(await original<typeof import("@/features/knowledge/api/engines")>()),
  getEngineModelOptions: fixture.models,
  getLlamaIndexConfig: async () => ({}),
  getGraphRagConfig: async () => ({}),
}));
vi.mock("@/features/knowledge/api/files", async (original) => ({
  ...(await original<typeof import("@/features/knowledge/api/files")>()),
  listKnowledgeBaseFiles: async () => [],
}));

const local = { profile_id: "studypilot-local", model_id: "terms-v1" };
const remote = { profile_id: "existing", model_id: "model-1" };
const models = {
  embedding: {
    active: remote,
    options: [{ ...remote, profile_name: "Existing", label: "Existing model" }],
  },
};
const localName = "Local keyword index (no API key)";
const name = "study-local";
const kb = {
  name,
  status: "ready",
  metadata: {
    embedding_selection: local,
    embedding_status: "ready",
    embedding_model: "studypilot-terms-v1",
    embedding_dim: 1024,
  },
  statistics: {
    raw_documents: 1,
    rag_provider: "llamaindex",
    active_match: true,
    index_versions: [],
  },
} as unknown as KnowledgeBase;

beforeEach(() => {
  fixture.models.mockReset().mockResolvedValue(models);
  fixture.request
    .mockReset()
    .mockResolvedValue({
      ok: true,
      json: async () => ({ task_id: null, files: [] }),
    });
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => {
      throw new Error("Unexpected network access");
    }),
  );
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function createProps() {
  return {
    isOpen: true,
    onClose: vi.fn(),
    providers: [
      { id: "llamaindex", name: "LlamaIndex", description: "Index" },
      { id: "graphrag", name: "GraphRAG", description: "Graph" },
    ],
    uploadPolicy: DEFAULT_UPLOAD_POLICY,
    onCreate: vi.fn(
      async (input: Parameters<typeof createKnowledgeBase>[0]) => {
        await createKnowledgeBase(input);
      },
    ),
    onConnectLinkedFolder: vi.fn(),
    onConnectObsidian: vi.fn(),
    onConnectLightRagServer: vi.fn(),
    onConnectWeKnora: vi.fn(),
    onConnectMarginNote4: vi.fn(),
    onConnectIma: vi.fn(),
  };
}
function create(input = createProps()) {
  const view = render(<CreateKbModal {...input} />);
  fireEvent.change(screen.getByPlaceholderText("e.g. project-papers"), {
    target: { value: name },
  });
  return view;
}
const localRadio = () => screen.getByRole("radio", { name: localName });
const configured = () =>
  screen.getByRole("radio", { name: "Configured embedding model" });
const submit = () => screen.getByRole("button", { name: "Create" });
function selectFile(filename: string) {
  const input = document.querySelector(
    'input[type="file"]:not([webkitdirectory])',
  )!;
  fireEvent.change(input, {
    target: {
      files: [new File(["original"], filename, { type: "application/pdf" })],
    },
  });
}
function body(call = 0): FormData {
  return fixture.request.mock.calls[call][1].body;
}

it("preserves the configured default unless local indexing is chosen", async () => {
  create();
  expect(configured()).toBeChecked();
  await waitFor(() => expect(submit()).toBeEnabled());
  fireEvent.click(submit());
  await waitFor(() =>
    expect(body().get("embedding_model")).toBe(JSON.stringify(remote)),
  );
});

it("keeps a local choice across late catalog loading and posts only its fixed binding", async () => {
  let resolve!: (arg: typeof models) => void;
  fixture.models.mockReturnValue(
    new Promise<typeof models>((done) => {
      resolve = done;
    }),
  );
  const view = create();
  expect(submit()).toBeDisabled();
  fireEvent.click(localRadio());
  expect(submit()).toBeEnabled();
  expect(
    screen.queryByRole("combobox", { name: "Embedding model" }),
  ).toBeNull();
  expect(
    screen.getByText(/Asking AI still requires separate permission/),
  ).toBeInTheDocument();
  selectFile("first.pdf");
  await act(async () => resolve(models));
  expect(localRadio()).toBeChecked();
  fireEvent.click(submit());
  await waitFor(() => expect(fixture.request).toHaveBeenCalledTimes(1));
  expect(body().get("embedding_model")).toBe(JSON.stringify(local));
  expect(body().get("rag_provider")).toBe("llamaindex");
  expect((body().get("files") as File).name).toBe("first.pdf");
  view.unmount();
  render(
    <KbDocumentsSection
      kb={kb}
      uploadPolicy={DEFAULT_UPLOAD_POLICY}
      history={[]}
      onClearHistory={vi.fn()}
      onUpload={async (files, destSubdir) =>
        uploadKnowledgeBaseFiles(name, files, { destSubdir })
      }
    />,
  );
  expect(
    screen.getByText(/New files use this knowledge base/),
  ).toBeInTheDocument();
  selectFile("second.pdf");
  fireEvent.click(screen.getByRole("button", { name: "Upload" }));
  await waitFor(() => expect(fixture.request).toHaveBeenCalledTimes(2));
  expect(fixture.request.mock.calls[1][0]).toBe(
    "/api/knowledge-bases/study-local/upload",
  );
  expect((body(1).get("files") as File).name).toBe("second.pdf");
  expect(body(1).has("embedding_model")).toBe(false);
});

it("permits local creation during catalog failure and restores normal checks when toggled off", async () => {
  fixture.models.mockRejectedValue(new Error("catalog unavailable"));
  create();
  await screen.findByText("catalog unavailable");
  expect(submit()).toBeDisabled();
  fireEvent.click(localRadio());
  expect(submit()).toBeEnabled();
  fireEvent.click(configured());
  expect(submit()).toBeDisabled();
  fireEvent.click(localRadio());
  fireEvent.click(submit());
  await waitFor(() =>
    expect(body().get("embedding_model")).toBe(JSON.stringify(local)),
  );
});

it("does not grant local mode to other engines or carry it into another create dialog", async () => {
  fixture.models.mockResolvedValue({ embedding: { options: [] } });
  const props = createProps();
  const view = create(props);
  await screen.findByText("Configure an embedding model in Settings first.");
  expect(submit()).toBeDisabled();
  fireEvent.click(localRadio());
  expect(submit()).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: /GraphRAG/ }));
  expect(screen.queryByRole("radio", { name: localName })).toBeNull();
  expect(submit()).toBeDisabled();
  view.rerender(<CreateKbModal {...props} isOpen={false} />);
  view.rerender(<CreateKbModal {...props} />);
  await waitFor(() => expect(configured()).toBeChecked());
});

it("does not bypass missing engine requirements", async () => {
  const props = createProps();
  create({
    ...props,
    providers: props.providers.map((p) => ({ ...p, configured: false })),
  });
  await screen.findByRole("option", { name: /Existing model/ });
  fireEvent.click(localRadio());
  expect(submit()).toBeDisabled();
});

it("keeps local indexing on rebuild even without a model catalog", async () => {
  fixture.models.mockRejectedValue(new Error("catalog unavailable"));
  render(
    <KbIndexVersionsSection
      kb={kb}
      onReindex={async (fp, m) => {
        await reindexKnowledgeBase(name, fp, m);
      }}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Re-index" }));
  await waitFor(() => expect(fixture.models).toHaveBeenCalled());
  expect(localRadio()).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Start full re-index" }));
  await waitFor(() =>
    expect(body().get("embedding_model")).toBe(JSON.stringify(local)),
  );
});

it("preserves an empty local index on reopen when the engine field is omitted", async () => {
  const onReindex = vi.fn(async () => {});
  const empty = {
    ...kb,
    statistics: { raw_documents: 0, index_versions: [] },
  } as KnowledgeBase;
  render(<KbIndexVersionsSection kb={empty} onReindex={onReindex} />);
  const open = () => fireEvent.click(screen.getByRole("button", { name: "Change model" }));
  open();
  expect(localRadio()).toBeChecked();
  fireEvent.click(configured());
  await screen.findByRole("option", { name: /Existing model/ });
  fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
  open();
  expect(localRadio()).toBeChecked();
  fireEvent.click(screen.getByRole("button", { name: "Save model" }));
  await waitFor(() =>
    expect(onReindex).toHaveBeenCalledExactlyOnceWith(undefined, local),
  );
});

it("does not switch an existing configured index to local when the catalog is empty", async () => {
  fixture.models.mockResolvedValue({ embedding: { options: [] } });
  const onReindex = vi.fn(async () => {});
  render(
    <KbIndexVersionsSection
      kb={{
        ...kb,
        metadata: {
          ...kb.metadata,
          embedding_selection: remote,
          embedding_model: "old",
        },
      }}
      onReindex={onReindex}
    />,
  );
  fireEvent.click(screen.getByRole("button", { name: "Re-index" }));
  await screen.findByText("Configure an embedding model in Settings first.");
  const confirm = screen.getByRole("button", { name: "Start full re-index" });
  expect(confirm).toBeDisabled();
  fireEvent.click(localRadio());
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(onReindex).toHaveBeenCalledExactlyOnceWith(undefined, local),
  );
});
