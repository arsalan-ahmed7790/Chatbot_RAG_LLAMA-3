import { Turn } from './api';

// Chats are saved only in the visitor's own browser, never on the server
const CHATS_KEY = 'uet-chatbot-chats';
const OPEN_CHAT_KEY = 'uet-chatbot-open-chat';
const MAX_CHATS = 50;

export interface SavedChat {
    id: string;
    updatedAt: number;
    turns: Turn[]; // never empty
}

// Used when the browser blocks storage, for example in some private windows
let memory: SavedChat[] | null = null;

const isChat = (chat: SavedChat | null) =>
    typeof chat?.id === 'string' &&
    typeof chat.updatedAt === 'number' &&
    Array.isArray(chat.turns) &&
    chat.turns.length > 0 &&
    chat.turns.every((turn) => typeof turn?.question === 'string');

export function loadChats(): SavedChat[] {
    if (memory) return memory;
    try {
        const saved = JSON.parse(localStorage.getItem(CHATS_KEY) ?? '[]');
        return Array.isArray(saved) ? saved.filter(isChat) : [];
    } catch {
        return [];
    }
}

function store(chats: SavedChat[]) {
    const newest = [...chats].sort((a, b) => b.updatedAt - a.updatedAt).slice(0, MAX_CHATS);
    if (!memory) {
        // When the storage is full, the oldest chats make room
        for (let count = newest.length; count >= 0; count = count > 1 ? Math.floor(count / 2) : count - 1) {
            try {
                localStorage.setItem(CHATS_KEY, JSON.stringify(newest.slice(0, count)));
                if (count > 0 || newest.length === 0) return newest.slice(0, count);
            } catch {
                // try again with fewer chats
            }
        }
    }
    memory = newest;
    return newest;
}

// Each change starts from what is saved now, so two open tabs do not overwrite each other's chats
export const saveChat = (id: string, turns: Turn[]) =>
    store([...loadChats().filter((chat) => chat.id !== id), { id, updatedAt: Date.now(), turns }]);

export const deleteChat = (id: string) => store(loadChats().filter((chat) => chat.id !== id));

export const deleteAllChats = () => store([]);

export function onChatsChangedInOtherTab(callback: () => void) {
    const listener = (event: StorageEvent) => {
        if (event.key === CHATS_KEY || event.key === null) callback();
    };
    window.addEventListener('storage', listener);
    return () => window.removeEventListener('storage', listener);
}

// The open chat is remembered per tab: a refresh continues it, a new visit starts with an empty page
export function loadOpenChatId() {
    try {
        return sessionStorage.getItem(OPEN_CHAT_KEY);
    } catch {
        return null;
    }
}

export function saveOpenChatId(id: string | null) {
    try {
        if (id) sessionStorage.setItem(OPEN_CHAT_KEY, id);
        else sessionStorage.removeItem(OPEN_CHAT_KEY);
    } catch {
        // storage is blocked, so a refresh starts a new chat
    }
}
