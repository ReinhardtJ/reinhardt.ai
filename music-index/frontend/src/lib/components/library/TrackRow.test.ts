import { fireEvent, render } from "@testing-library/svelte";
import { expect, it, vi } from "vitest";
import { createApiClient } from "../../api/client";
import type { Track } from "../../api/types";
import { appContext, MusicIndexApp } from "../../state/app.svelte";
import Player from "../layout/Player.svelte";
import TrackRow from "./TrackRow.svelte";

const track = { id: 1, display_title: "Song", present: true, sha256: "local" } as Track;

it("plays from the cover, shares the controls and keeps details separate", async () => {
  const app = new MusicIndexApp(createApiClient());
  const context = appContext(app);
  const bar = render(Player, { context });
  const row = render(TrackRow, { context, props: { track } });
  const audio = app.player.audio;
  const play = vi.spyOn(audio, "play").mockResolvedValue();
  const pause = vi.spyOn(audio, "pause").mockImplementation(() => {});

  expect(audio.hasAttribute("src")).toBe(false);
  await fireEvent.click(row.getByRole("button", { name: "Abspielen · Song" }));
  expect(audio.getAttribute("src")).toBe("/api/audio/local");
  expect(play).toHaveBeenCalledOnce();
  expect(app.drawer.open).toBe(false);

  Object.defineProperty(audio, "paused", { value: false });
  await fireEvent.play(audio);
  await fireEvent.input(bar.getByRole("slider"), { target: { value: "0.25" } });
  expect(audio.volume).toBe(0.25);
  await fireEvent.click(bar.getByRole("button", { name: "Pause" }));
  expect(pause).toHaveBeenCalledOnce();

  await fireEvent.click(row.getByRole("button", { name: /Song Interpret fehlt/ }));
  expect(app.drawer.open).toBe(true);
  expect(play).toHaveBeenCalledOnce();
});

it("only offers details for a missing file even if its hash is still known", () => {
  const app = new MusicIndexApp(createApiClient());
  const row = render(TrackRow, {
    context: appContext(app),
    props: { track: { ...track, present: false } },
  });
  expect(row.getAllByRole("button")).toHaveLength(1);
  expect(row.queryByRole("button", { name: /Abspielen/ })).toBeNull();
});
