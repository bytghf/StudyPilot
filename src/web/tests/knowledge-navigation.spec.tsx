import React, { Suspense } from "react";
import {
  act,
  cleanup,
  fireEvent,
  render,
  screen,
  waitFor,
} from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import KnowledgePage from "@/components/knowledge/KnowledgePage";
import { knowledgeBaseRoute } from "@/lib/resource-routes";

const first = "account:kb:微积分 01";
const second = "workspace:alpha:kb:微积分 01";
const refs = [first, second];
const data = vi.hoisted(() => ({
  create: vi.fn(),
  get: vi.fn(),
  loading: false,
  t: (k: string) => k,
}));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: data.t }) }));
vi.mock("next/navigation", () => ({
  usePathname: () => window.location.pathname,
  useSearchParams: () => new URLSearchParams(window.location.search),
}));
vi.mock("next/dynamic", async () => ({
  default: (await import("react")).lazy,
}));
vi.mock("@/lib/api", () => ({
  apiUrl: (path: string) => path,
  apiFetch: data.get,
}));
vi.mock("@/hooks/useKnowledgeBases", () => ({
  useKnowledgeBases: () => ({
    createKb: data.create,
    loading: data.loading,
    setError: vi.fn(),
    kbs: refs.map((id) => ({ id, name: "微积分 01" })),
    providers: [{ id: "llamaindex" }],
    historyByKb: {},
    tasksByKb: {},
  }),
}));
vi.mock("@/components/knowledge/KnowledgeHome", () => ({
  default: ({
    onOpenKb,
    onCreate,
    onOpenEngine,
    activeSection,
  }: {
    onOpenKb: (kb: string) => void;
    onCreate: () => void;
    onOpenEngine: (id: string) => void;
    activeSection: string;
  }) => (
    <div>
      <p>{activeSection}</p>
      <button onClick={onCreate}>new</button>
      <button onClick={() => onOpenEngine("llamaindex")}>engines</button>
      {refs.map((ref) => (
        <button key={ref} onClick={() => onOpenKb(ref)}>
          {ref}
        </button>
      ))}
    </div>
  ),
}));
vi.mock("@/components/knowledge/KnowledgeBaseDetail", () => ({
  default: ({ kb, onBack }: { kb?: { id: string }; onBack: () => void }) => (
    <div>
      <p>{kb?.id ?? "unavailable"}</p>
      <button onClick={onBack}>return</button>
    </div>
  ),
}));
vi.mock("@/components/knowledge/CreateKbModal", () => ({
  default: ({
    onCreate,
  }: {
    onCreate: (value: { name: string }) => Promise<void>;
  }) => (
    <button onClick={() => void onCreate({ name: "微积分 01" })}>
      confirm
    </button>
  ),
}));

function page() {
  return (
    <Suspense fallback={null}>
      <KnowledgePage />
    </Suspense>
  );
}
function visit(path: string) {
  window.history.replaceState(null, "", path);
}
beforeEach(() => {
  data.loading = false;
  data.create
    .mockReset()
    .mockImplementation((_: unknown, ack: (id: string) => void) => {
      ack(second);
      return Promise.resolve({ id: second });
    });
  data.get.mockReset().mockResolvedValue({ ok: false });
  visit("/knowledge-bases?dt_workspace=alpha");
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  visit("/");
});

it("commits the encoded ID on acknowledgement before a slow list refresh and survives reload", async () => {
  visit(
    "/knowledge-bases?dt_workspace=alpha&section=engines&from=reader#focus",
  );
  let finish!: () => void;
  data.create.mockImplementation((_: unknown, ack: (id: string) => void) => {
    ack(second);
    return new Promise((resolve) => {
      finish = () => resolve({ id: second });
    });
  });
  const view = render(page());
  fireEvent.click(screen.getByText("new"));
  fireEvent.click(await screen.findByText("confirm"));
  expect(location.pathname).toBe(knowledgeBaseRoute(second));
  expect(location.search).toBe("?dt_workspace=alpha&from=reader");
  expect(location.hash).toBe("#focus");
  view.unmount();
  data.loading = true;
  const reload = render(page());
  expect(location.pathname).toBe(knowledgeBaseRoute(second));
  data.loading = false;
  reload.rerender(page());
  expect(await screen.findByText(second)).toBeInTheDocument();
  await act(async () => finish());
  expect(location.pathname).toBe(knowledgeBaseRoute(second));
});

it("uses the current URL on list return, switching same-name bases and history traversal", async () => {
  const view = render(page());
  fireEvent.click(screen.getByText(first));
  expect(location.pathname).toBe(knowledgeBaseRoute(first));
  view.rerender(page());
  fireEvent.click(await screen.findByText("return"));
  expect(location.pathname).toBe("/knowledge-bases");
  view.rerender(page());
  fireEvent.click(screen.getByText(second));
  view.rerender(page());
  expect(await screen.findByText(second)).toBeInTheDocument();
  const navigate = async (direction: "back" | "forward") => {
    const completed = new Promise((resolve) =>
      window.addEventListener("popstate", resolve, { once: true }),
    );
    history[direction]();
    await completed;
    view.rerender(page());
  };
  await navigate("back");
  expect(screen.getByText("knowledge-bases")).toBeInTheDocument();
  await navigate("back");
  expect(await screen.findByText(first)).toBeInTheDocument();
  await navigate("forward");
  await navigate("forward");
  expect(await screen.findByText(second)).toBeInTheDocument();
  expect(location.search).toBe("?dt_workspace=alpha");
});

it("ignores a delayed creation after leaving a workspace, even after returning to the same URL", async () => {
  let send!: () => void;
  data.create.mockImplementation(
    (_: unknown, ack: (id: string) => void) =>
      new Promise((resolve) => {
        send = () => {
          ack(second);
          resolve({ id: second });
        };
      }),
  );
  const view = render(page());
  fireEvent.click(screen.getByText("new"));
  fireEvent.click(await screen.findByText("confirm"));
  visit("/knowledge-bases?dt_workspace=beta");
  view.rerender(page());
  visit("/knowledge-bases?dt_workspace=alpha");
  view.rerender(page());
  await act(async () => send());
  expect(location.pathname).toBe("/knowledge-bases");
});

it("ignores a stale move alias after selecting another base", async () => {
  let complete!: () => void;
  data.get.mockImplementation(
    () =>
      new Promise((resolve) => {
        complete = () =>
          resolve({ ok: true, json: async () => ({ id: second }) });
      }),
  );
  visit("/knowledge-bases/moved?dt_workspace=alpha");
  const view = render(page());
  await waitFor(() => expect(data.get).toHaveBeenCalled());
  visit(knowledgeBaseRoute(first) + "?dt_workspace=alpha");
  view.rerender(page());
  await act(async () => complete());
  expect(location.pathname).toBe(knowledgeBaseRoute(first));
  expect(await screen.findByText(first)).toBeInTheDocument();
});

it("replaces a resolved alias while retaining scope and avoids guessing ambiguous names", async () => {
  data.get.mockResolvedValue({ ok: true, json: async () => ({ id: first }) });
  visit("/knowledge-bases/moved?dt_workspace=alpha");
  const length = history.length;
  const view = render(page());
  await waitFor(() =>
    expect(location.pathname).toBe(knowledgeBaseRoute(first)),
  );
  expect(location.search).toBe("?dt_workspace=alpha");
  expect(history.length).toBe(length);
  visit(knowledgeBaseRoute("微积分 01"));
  view.rerender(page());
  expect(await screen.findByText("unavailable")).toBeInTheDocument();
  expect(location.pathname).toBe(knowledgeBaseRoute("微积分 01"));
  expect(data.get).toHaveBeenCalledTimes(1);
});
