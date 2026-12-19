import { fireEvent, render, waitFor } from "@testing-library/svelte";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../../api/client";
import type { Track } from "../../api/types";
import { buildCatalog } from "../../domain/catalog";
import { listTracks } from "../../domain/library";
import { appContext, MusicIndexApp } from "../../state/app.svelte";
import TrackRow from "../library/TrackRow.svelte";
import OriginalStatus from "./OriginalStatus.svelte";

function setup() {
  const api = createApiClient();
  const save = vi.spyOn(api, "setOriginal");
  const app = new MusicIndexApp(api);
  const track = {
    id: 1, display_title: "Song", present: true, sha256: "local", original: "unknown",
  } as Track;
  app.library.catalog = buildCatalog({
    tracks: [track], albums: [], research: {}, kinds: {}, modified: 1,
  });
  const context = appContext(app);
  return { app, context, track, save };
}

it("shares edits between a playlist row and another editor without opening details", async () => {
  const { app, context, track, save } = setup();
  save.mockResolvedValue({ original: "yes", modified: 2 });
  const row = render(TrackRow, { context, props: { track: { ...track, playlistPosition: 2 } } });
  const rowSelect = row.getByRole("combobox") as HTMLSelectElement;
  const editor = render(OriginalStatus, { context, props: { track } });
  const other = editor.container.querySelector("select")!;
  await fireEvent.change(rowSelect, { target: { value: "yes" } });
  expect(save).toHaveBeenCalledWith(1, { sha256: "local", previous: "unknown", original: "yes" });
  expect(app.drawer.open).toBe(false);
  expect(other.value).toBe("yes");
  expect(listTracks(app.catalog!, { original: "unknown" })).toHaveLength(0);
  expect(app.catalog!.modified).toBe(2);

  save.mockResolvedValue({ original: "no", modified: 3 });
  await fireEvent.change(other, { target: { value: "no" } });
  expect(rowSelect.value).toBe("no");
  expect(app.catalog!.local[0]!.original).toBe("no");
});

it("restores the saved status and reports a failed write", async () => {
  const { context, track, save } = setup();
  save.mockRejectedValue(new Error("conflict"));
  const view = render(OriginalStatus, { context, props: { track } });
  const select = view.getByRole("combobox") as HTMLSelectElement;
  await fireEvent.change(select, { target: { value: "no" } });
  await waitFor(() => expect(view.getByRole("alert")).toBeTruthy());
  expect(select.value).toBe("unknown");
  expect(select.disabled).toBe(false);
});

it.each([{ present: false }, { multiple_versions: true }])(
  "leaves a track read-only when there is no unique local version (%o)", flags => {
    const { context, track } = setup();
    const view = render(OriginalStatus, { context, props: { track: { ...track, ...flags } } });
    expect(view.queryByRole("combobox")).toBeNull();
  },
);
