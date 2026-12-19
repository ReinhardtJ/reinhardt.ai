import axios, { type AxiosInstance } from "axios";
import type { ExchangeRates } from "../domain/budget";
import type { LibraryResponse, ProcurementItem, ProcurementTarget, TrackDetail } from "./types";

export interface ApiClient {
  library(): Promise<LibraryResponse>;
  track(id: number): Promise<TrackDetail>;
  /** Shopping-list edits. Each resolves to the complete list in its new order. */
  addToList(target: ProcurementTarget): Promise<ProcurementItem[]>;
  removeFromList(id: number): Promise<ProcurementItem[]>;
  reorderList(ids: number[]): Promise<ProcurementItem[]>;
}

type ListResponse = { items: ProcurementItem[] };

export function createApiClient(http: AxiosInstance = axios.create({ baseURL: "/api" })): ApiClient {
  return {
    async library() {
      const { data } = await http.get<LibraryResponse>("/library");
      return data;
    },
    async track(id) {
      const { data } = await http.get<TrackDetail>(`/tracks/${id}`);
      return data;
    },
    async addToList(target) {
      const { data } = await http.post<ListResponse>("/procurement", target);
      return data.items;
    },
    async removeFromList(id) {
      const { data } = await http.delete<ListResponse>(`/procurement/${id}`);
      return data.items;
    },
    async reorderList(ids) {
      const { data } = await http.put<ListResponse>("/procurement", { ids });
      return data.items;
    },
  };
}

export const audioUrl = (sha256: string) => "/api/audio/" + encodeURIComponent(sha256);

/** Image URLs are used directly by <img>, so they are plain strings. */
export const coverUrl = (sha256: string) => "/api/covers/" + sha256;
export const albumCoverUrl = (groupMbid: string) =>
  "/api/album-covers/" + encodeURIComponent(groupMbid);

/** Fetched independently so a missing reference rate cannot prevent browsing. */
export async function exchangeRates() {
  const { data } = await axios.get<ExchangeRates | null>(
    "/api/exchange-rates", { timeout: 6500 },
  );
  return data;
}
