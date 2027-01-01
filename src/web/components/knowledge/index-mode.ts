import type { EmbeddingModelSelection } from "@/features/knowledge/model/types";
import type { useEmbeddingModels } from "@/hooks/useEmbeddingModels";
import { kbProvider, type KnowledgeBase } from "@/lib/knowledge-helpers";

const LOCAL_TERMS: EmbeddingModelSelection = {
  profile_id: "studypilot-local",
  model_id: "terms-v1",
};

function isLocalTerms(selection: EmbeddingModelSelection) {
  return (
    selection.profile_id === LOCAL_TERMS.profile_id &&
    selection.model_id === LOCAL_TERMS.model_id
  );
}

export function hasLocalIndex(kb: KnowledgeBase) {
  const selection = kb.metadata?.embedding_selection;
  return (
    kbProvider(kb) === "llamaindex" &&
    (selection
      ? isLocalTerms(selection)
      : kb.metadata?.embedding_model === "studypilot-terms-v1")
  );
}

// Keep the local choice separate so a late catalog response cannot overwrite it.
export function indexSelection(
  provider: string,
  local: boolean,
  catalog: ReturnType<typeof useEmbeddingModels>,
) {
  if (provider === "llamaindex" && local) return LOCAL_TERMS;
  if (
    catalog.loading ||
    catalog.error ||
    !catalog.selection ||
    isLocalTerms(catalog.selection)
  )
    return undefined;
  return catalog.selection;
}
