// The state of the page in one place, for React and for the controller.
import { useSyncExternalStore } from "react";

export type Store<T> = {
  get(): T;
  set(patch: Partial<T>): void;
  subscribe(fn: () => void): () => void;
};

export function createStore<T>(initial: T): Store<T> {
  let state = initial;
  const listeners = new Set<() => void>();
  return {
    get: () => state,
    set(patch) {
      state = { ...state, ...patch };
      for (const listener of [...listeners]) listener();
    },
    subscribe(fn) {
      listeners.add(fn);
      return () => void listeners.delete(fn);
    },
  };
}

/** The selector must give a part of the state, not a new object: React compares with `Object.is`. */
export function useStore<T, S>(store: Store<T>, selector: (s: T) => S): S {
  return useSyncExternalStore(store.subscribe, () => selector(store.get()));
}
