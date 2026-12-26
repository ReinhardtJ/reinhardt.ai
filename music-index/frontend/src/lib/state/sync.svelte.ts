import type { ApiClient } from "../api/client";
import type { SyncStatus } from "../api/types";

/** The last sync. Loaded on its own, so a failure cannot prevent browsing. */
export class SyncState {
  status = $state.raw<SyncStatus | null>(null);
  dismissError = $state(false);

  constructor(private readonly api: ApiClient) {}

  /** Something a person should look at. */
  get needsAttention() {
    const s = this.status;
    return Boolean(s?.attempted_at && (s.error || s.stale || s.issues.length));
  }

  async refresh() {
    this.dismissError = false;
    try {
      this.status = await this.api.syncStatus();
    } catch (err) {
      console.error(err);
      this.status = null;
    }
  }

  async dismiss(id: number) {
    try {
      await this.api.dismissSyncIssue(id);
      await this.refresh();
    } catch (err) {
      console.error(err);
      this.dismissError = true;
    }
  }
}
