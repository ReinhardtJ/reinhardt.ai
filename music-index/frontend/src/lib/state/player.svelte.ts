import { audioUrl } from "../api/client";
import type { Track } from "../api/types";

export function playable(track: Track): track is Track & { sha256: string } {
  return track.present && !!track.sha256 && !track.error;
}

/** One shared audio element keeps playing when filters or pages change. */
export class PlayerState {
  audio!: HTMLAudioElement;
  track = $state.raw<Track | null>(null);
  playing = $state(false);
  failed = $state(false);

  async toggle(track = this.track) {
    if (!track || !playable(track)) return;
    if (track.sha256 !== this.track?.sha256 || this.failed) {
      this.track = track;
      this.failed = false;
      this.audio.src = audioUrl(track.sha256);
    } else if (!this.audio.paused) {
      this.audio.pause();
      return;
    }

    try {
      await this.audio.play();
    } catch (error) {
      // Pausing or switching tracks can interrupt a pending play request.
      if (error instanceof DOMException && error.name === "AbortError") return;
      if (this.track === track) this.fail();
    }
  }

  fail() {
    this.playing = false;
    this.failed = true;
  }
}
