import { useCallback, useEffect, useRef, useState } from "react";
import { clearDraft, loadDraft, saveDraft } from "../utils/format";

interface Options {
  requestId: string;
  initialTitle: string;
  initialMarkdown: string;
}

/**
 * Brief editor state with local draft persistence.
 * All edits live in state; "Copy Brief" always reads the latest edited values.
 * A draft is only persisted locally in this browser (never sent to a server).
 */
export function useBriefDraft({ requestId, initialTitle, initialMarkdown }: Options) {
  const [title, setTitle] = useState(initialTitle);
  const [markdown, setMarkdown] = useState(initialMarkdown);
  const [hasSavedDraft, setHasSavedDraft] = useState(false);
  const [draftSavedAt, setDraftSavedAt] = useState<string | null>(null);
  const [restoredNotice, setRestoredNotice] = useState(false);
  const dirty = useRef(false);

  // Load any existing draft for this request on mount.
  useEffect(() => {
    const draft = loadDraft(requestId);
    if (draft && (draft.title !== initialTitle || draft.markdown !== initialMarkdown)) {
      setTitle(draft.title);
      setMarkdown(draft.markdown);
      setHasSavedDraft(true);
      setDraftSavedAt(draft.editedAt);
      setRestoredNotice(true);
    } else {
      setTitle(initialTitle);
      setMarkdown(initialMarkdown);
      setHasSavedDraft(false);
      setDraftSavedAt(null);
      setRestoredNotice(false);
    }
    dirty.current = false;
  }, [requestId, initialTitle, initialMarkdown]);

  const persist = useCallback(
    (nextTitle: string, nextMarkdown: string) => {
      const editedAt = new Date().toISOString();
      saveDraft(requestId, { title: nextTitle, markdown: nextMarkdown, editedAt });
      setHasSavedDraft(true);
      setDraftSavedAt(editedAt);
    },
    [requestId],
  );

  const updateTitle = useCallback(
    (value: string) => {
      setTitle(value);
      dirty.current = true;
      persist(value, markdown);
    },
    [markdown, persist],
  );

  const updateMarkdown = useCallback(
    (value: string) => {
      setMarkdown(value);
      dirty.current = true;
      persist(title, value);
    },
    [title, persist],
  );

  const saveNow = useCallback(() => {
    persist(title, markdown);
  }, [persist, title, markdown]);

  const restoreDraft = useCallback(() => {
    const draft = loadDraft(requestId);
    if (draft) {
      setTitle(draft.title);
      setMarkdown(draft.markdown);
      setDraftSavedAt(draft.editedAt);
      setHasSavedDraft(true);
      setRestoredNotice(true);
      return true;
    }
    return false;
  }, [requestId]);

  const resetToOriginal = useCallback(() => {
    clearDraft(requestId);
    setTitle(initialTitle);
    setMarkdown(initialMarkdown);
    setHasSavedDraft(false);
    setDraftSavedAt(null);
    setRestoredNotice(false);
    dirty.current = false;
  }, [requestId, initialTitle, initialMarkdown]);

  /** The full copyable document: the edited title heading + edited markdown body. */
  const getCopyableText = useCallback(() => {
    const t = title.trim() || initialTitle;
    const body = markdown.replace(/^#\s+.*(\r?\n)+/, "");
    return `# ${t}\n\n${body.trim()}\n`;
  }, [title, markdown, initialTitle]);

  const isEdited = title.trim() !== initialTitle.trim() || markdown !== initialMarkdown;

  return {
    title,
    markdown,
    setTitle: updateTitle,
    setMarkdown: updateMarkdown,
    saveNow,
    restoreDraft,
    resetToOriginal,
    hasSavedDraft,
    draftSavedAt,
    restoredNotice,
    dismissRestoredNotice: () => setRestoredNotice(false),
    getCopyableText,
    isEdited,
  };
}
