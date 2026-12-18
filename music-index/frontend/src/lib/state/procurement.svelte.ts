import type { ApiClient } from "../api/client";
import type { ProcurementItem, ProcurementTarget } from "../api/types";
import { moved, sameTarget } from "../domain/procurement";

export const SAVE_ERROR = "Änderung konnte nicht gespeichert werden. Bitte neu laden.";

/** The shopping list. The server answers every edit with the complete list, which replaces ours. */
export class ProcurementState {
  items = $state.raw<ProcurementItem[]>([]);
  error = $state<string | null>(null);
  busy = $state(false);

  constructor(private readonly api: ApiClient) {}

  reset(items: ProcurementItem[]) {
    this.items = items;
    this.error = null;
  }

  /** 1-based place on the list, or 0. */
  placeOf(target: ProcurementTarget) {
    return this.items.findIndex((e) => sameTarget(e, target)) + 1;
  }

  add(target: ProcurementTarget) {
    return this.#save(() => this.api.addToList(target));
  }

  remove(id: number) {
    return this.#save(() => this.api.removeFromList(id));
  }

  /** Show the new order at once; the server's answer confirms or corrects it. */
  move(id: number, index: number) {
    const order = moved(this.items.map((e) => e.id), id, index);
    const byId = new Map(this.items.map((e) => [e.id, e]));
    this.items = order.map((other) => byId.get(other)!);
    return this.#save(() => this.api.reorderList(order));
  }

  async #save(request: () => Promise<ProcurementItem[]>) {
    this.busy = true;
    try {
      this.items = await request();
      this.error = null;
    } catch (err) {
      console.error(err);
      this.error = SAVE_ERROR;
    } finally {
      this.busy = false;
    }
  }
}
