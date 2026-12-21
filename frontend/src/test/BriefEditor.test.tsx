import { describe, expect, it, vi, beforeEach } from "vitest";
import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { BriefEditor } from "../pages/BriefEditor";
import { analysisFixture, BRIEF_MARKDOWN } from "./fixtures";
import * as format from "../utils/format";

describe("BriefEditor", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("copies the latest edited title and markdown, not the original", async () => {
    const copySpy = vi.spyOn(format, "copyText").mockResolvedValue(true);
    const user = userEvent.setup();
    render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);

    const titleInput = screen.getByLabelText(/document title/i);
    await user.clear(titleInput);
    await user.type(titleInput, "Pune Bakery Site — Scope v2");

    const editor = screen.getByLabelText(/brief markdown/i);
    await user.type(editor, "\n\n## My note\nClient prefers warm colours.");

    await user.click(screen.getAllByTestId("copy-brief")[0]);
    expect(copySpy).toHaveBeenCalledTimes(1);
    const copied = copySpy.mock.calls[0][0];
    expect(copied.startsWith("# Pune Bakery Site — Scope v2")).toBe(true);
    expect(copied).toContain("## My note");
    expect(copied).toContain("Client prefers warm colours.");
    // The old title heading is replaced, not duplicated
    expect(copied).not.toContain("# Bakery Website");
  });

  it("shows the edited content in the live preview", async () => {
    const user = userEvent.setup();
    render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    const editor = screen.getByLabelText(/brief markdown/i);
    await user.type(editor, "\n\nEdited paragraph for the client.");
    const preview = screen.getByTestId("brief-preview");
    expect(within(preview).getByText("Edited paragraph for the client.")).toBeInTheDocument();
  });

  it("ticking a deliverable updates the markdown checklist and the copied brief", async () => {
    const copySpy = vi.spyOn(format, "copyText").mockResolvedValue(true);
    const user = userEvent.setup();
    render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);

    const checkboxes = within(screen.getByTestId("deliverables-list")).getAllByRole("checkbox");
    expect(checkboxes.length).toBe(2);
    expect(checkboxes[0]).not.toBeChecked();
    await user.click(checkboxes[0]);
    expect(checkboxes[0]).toBeChecked();
    expect((screen.getByLabelText(/brief markdown/i) as HTMLTextAreaElement).value).toContain("- [x] Online menu");

    await user.click(screen.getAllByTestId("copy-brief")[0]);
    expect(copySpy.mock.calls[0][0]).toContain("- [x] Online menu");
    expect(copySpy.mock.calls[0][0]).toContain("- [ ] Contact form");
  });

  it("persists edits to a local draft and restores them on remount", async () => {
    const user = userEvent.setup();
    const { unmount } = render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    await user.type(screen.getByLabelText(/brief markdown/i), "\n\nSaved local edit.");
    unmount();

    render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    expect((screen.getByLabelText(/brief markdown/i) as HTMLTextAreaElement).value).toContain("Saved local edit.");
    expect(screen.getByText(/saved draft from this browser was restored/i)).toBeInTheDocument();
  });

  it("reset restores the generated brief and clears the draft", async () => {
    const user = userEvent.setup();
    render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    await user.type(screen.getByLabelText(/brief markdown/i), "\n\nTemporary edit.");
    await user.click(screen.getByRole("button", { name: /reset to generated/i }));
    const value = (screen.getByLabelText(/brief markdown/i) as HTMLTextAreaElement).value;
    expect(value).toBe(BRIEF_MARKDOWN);
    expect(format.loadDraft(format.requestFingerprint(analysisFixture.original_request))).toBeNull();
  });

  it("shows pending decisions and open questions alongside the document", () => {
    render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    expect(within(screen.getByTestId("pending-decisions")).getByText("Budget range")).toBeInTheDocument();
    expect(within(screen.getByTestId("open-questions")).getByText(/Should customers complete payments through the website/)).toBeInTheDocument();
  });
});

describe("draft fingerprinting", () => {
  it("maps the same request text to the same key regardless of whitespace or request id", () => {
    const a = format.requestFingerprint("I need a bakery website with a menu.");
    const b = format.requestFingerprint("  I need a bakery website\nwith a menu.  ");
    expect(a).toBe(b);
    expect(format.requestFingerprint("I need a different request.")).not.toBe(a);
  });

  it("restores edits when the same request is analysed again with a new request id", async () => {
    const user = userEvent.setup();
    const first = render(<BriefEditor result={analysisFixture} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    await user.type(screen.getByLabelText(/brief markdown/i), "\n\nPersisted across analyses.");
    first.unmount();

    const secondResult = { ...analysisFixture, request_id: "a-brand-new-random-id" };
    render(<BriefEditor result={secondResult} onBackToAnalysis={() => {}} onNewRequest={() => {}} />);
    expect((screen.getByLabelText(/brief markdown/i) as HTMLTextAreaElement).value).toContain("Persisted across analyses.");
    expect(screen.getByText(/saved draft from this browser was restored/i)).toBeInTheDocument();
  });
});
