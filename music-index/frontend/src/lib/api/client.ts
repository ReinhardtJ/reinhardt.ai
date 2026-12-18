import axios, { type AxiosInstance } from "axios";
import type { ExchangeRates } from "../domain/budget";
import type { LibraryResponse, TrackDetail } from "./types";

export interface ApiClient {
  library(): Promise<LibraryResponse>;
  track(id: number): Promise<TrackDetail>;
}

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
  };
}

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
