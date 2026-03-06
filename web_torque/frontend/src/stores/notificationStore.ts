import { create } from "zustand";

// ---------------------------------------------------------------------------
// Store shape
// ---------------------------------------------------------------------------

interface NotificationState {
  unreadCount: number;

  setUnreadCount: (n: number) => void;
  increment: () => void;
  decrement: () => void;
}

// ---------------------------------------------------------------------------
// Store
// ---------------------------------------------------------------------------

export const useNotificationStore = create<NotificationState>((set) => ({
  unreadCount: 0,

  setUnreadCount: (n) => set({ unreadCount: Math.max(0, n) }),

  increment: () => set((state) => ({ unreadCount: state.unreadCount + 1 })),

  decrement: () =>
    set((state) => ({ unreadCount: Math.max(0, state.unreadCount - 1) })),
}));
