<script lang="ts">
  import type { Track } from "../../api/types";
  import { trackCover } from "../../domain/covers";
  import { recordingMbid, tidalLink } from "../../domain/library";
  import { useApp } from "../../state/app.svelte";
  import { formatDate, formatDuration, formatNumber, formatSize, formatTimestamp, kbps } from "../../domain/format";
  import { LINK_STATES, tagName, TAG_NAMES } from "../../domain/vocabulary";
  import OriginalStatus from "../common/OriginalStatus.svelte";
  import DetailHeading from "./DetailHeading.svelte";
  import DetailText from "./DetailText.svelte";
  import Fields from "./Fields.svelte";
  import Intro from "./Intro.svelte";
  import Playlists from "./Playlists.svelte";
  import ProcurementToggle from "./ProcurementToggle.svelte";
  import ResearchSection from "./ResearchSection.svelte";
  import TrackTags from "./TrackTags.svelte";

  let { track: t }: { track: Track } = $props();
  const app = useApp();

  const identifiers = $derived.by(() => {
    const catalog = app.catalog;
    if (!catalog) return null;
    const mbid = recordingMbid(t, catalog);
    const isrcs = catalog.isrcs.get(t.id) ?? [];
    const tidal = tidalLink(t, catalog);
    if (!mbid && !isrcs.length && !tidal) return null;
    return {
      "MusicBrainz-ID": mbid,
      ISRC: isrcs.join(", "),
      TIDAL: tidal ? LINK_STATES[tidal.status] + (tidal.country ? " · " + tidal.country : "") : "Ungeprüft",
    };
  });

  const availability = $derived({
    Datei: t.present ? "Lokal vorhanden" : "Fehlt lokal",
    ...(t.source ? { Quelle: t.source } : {}),
    ...(t.purchased_on ? { Kaufdatum: t.purchased_on } : {}),
  });
  const listening = $derived({
    Wiedergaben: t.play_count,
    ...(t.last_played_at ? { "Zuletzt gehört": formatTimestamp(Date.parse(t.last_played_at) / 1000) } : {}),
    ...(t.favorite ? { Favorit: t.favorited_at ? "Seit " + formatDate(t.favorited_at) : "Ja" } : {}),
    ...(t.rating ? { Bewertung: t.rating + " von 5" } : {}),
  });
  const metadata = $derived({
    ...Object.fromEntries(Object.entries(TAG_NAMES).map(([k, name]) => [name, t[k as keyof typeof TAG_NAMES]])),
    Cover: t.has_cover ? "Eingebettet" : "Fehlt",
    "MusicBrainz-ID": t.recording_mbid,
  });
  const file = $derived({
    Format: [t.format, t.is_video ? "Video" : null, t.codec !== t.format ? t.codec : null]
      .filter(Boolean)
      .join(" · "),
    Dauer: formatDuration(t.duration_seconds),
    Bitrate: kbps(t.bitrate_bps) ? kbps(t.bitrate_bps) + " kb/s" : null,
    Abtastrate: t.sample_rate_hz ? formatNumber(t.sample_rate_hz) + " Hz" : null,
    ...(t.bit_depth ? { Bittiefe: t.bit_depth + " Bit" } : {}),
    Größe: formatSize(t.size_bytes ?? 0),
    Pfad: t.path,
    "SHA-256": t.sha256,
    "Index-ID": t.id,
  });
</script>

<Intro
  src={trackCover(t)}
  title={t.display_title}
  lines={[t.artist || "Interpret fehlt", t.album || "Album fehlt"]}
/>
<ProcurementToggle target={{ track_id: t.id }} />
<ResearchSection track={t} />
{#if t.error}
  <DetailText warn>{t.error}</DetailText>
{/if}
{#if t.placeholders.length}
  <DetailText warn>Platzhalter bei {t.placeholders.map(tagName).join(", ")}</DetailText>
{/if}
{#if t.missing_tags.length}
  <DetailText warn>Fehlende Tags · {t.missing_tags.map(tagName).join(", ")}</DetailText>
{/if}
{#if identifiers}
  <DetailHeading>Kennungen</DetailHeading>
  <Fields data={identifiers} />
{/if}
<DetailHeading>Verfügbarkeit</DetailHeading>
<div class="grid grid-cols-5 items-center gap-3 border-b border-zinc-800 py-2 text-sm">
  <span class="col-span-2 text-zinc-400">Original</span>
  <div class="col-span-3"><OriginalStatus track={t} /></div>
</div>
<Fields data={availability} />
{#if t.play_count || t.favorite || t.rating}
  <DetailHeading>Hörverhalten</DetailHeading>
  <Fields data={listening} />
{/if}
{#if t.playlists.length}
  <Playlists playlists={t.playlists} />
{/if}
{#if t.sha256}
  <DetailHeading>Metadaten</DetailHeading>
  <Fields data={metadata} />
  <DetailHeading>Dateidetails</DetailHeading>
  <Fields data={file} />
  <TrackTags track={t} />
{/if}
