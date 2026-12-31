import { FC, FormEvent, useEffect, useRef, useState } from 'react';
import { PaperAirplaneIcon } from '@heroicons/react/24/solid';
import Header from '../Header';
import Answer from './Answer';
import Welcome from './Welcome';
import HistoryPanel from './HistoryPanel';
import { askQuestion, errorMessage, Turn } from './api';
import {
    deleteAllChats,
    deleteChat,
    loadChats,
    loadOpenChatId,
    onChatsChangedInOtherTab,
    saveChat,
    SavedChat,
    saveOpenChatId
} from './history';

const INTERRUPTED = 'The page was closed before the answer arrived.';

const Chat: FC = () => {
    const [chats, setChats] = useState<SavedChat[]>(loadChats);
    const [openChatId, setOpenChatId] = useState(loadOpenChatId);
    const [waiting, setWaiting] = useState<string[]>([]); // chats whose answer has not arrived yet
    const [input, setInput] = useState('');
    const [showHistory, setShowHistory] = useState(false);
    const inputRef = useRef<HTMLInputElement>(null);
    const lastTurnRef = useRef<HTMLLIElement>(null);

    const turns = chats.find((chat) => chat.id === openChatId)?.turns ?? [];
    const loading = openChatId !== null && waiting.includes(openChatId);
    const lastTurn = turns[turns.length - 1];

    const openChat = (id: string | null) => {
        setOpenChatId(id);
        saveOpenChatId(id);
    };

    const ask = async (text: string) => {
        const question = text.trim();
        if (!question || loading) return;

        const id = turns.length > 0 && openChatId ? openChatId : `${Date.now()}-${Math.random()}`;
        const earlier = turns.filter((turn) => turn.answer);
        setChats(saveChat(id, [...earlier, { question }]));
        openChat(id);
        setInput('');
        setWaiting((ids) => [...ids, id]);

        let result: Partial<Turn>;
        try {
            result = await askQuestion(question, earlier);
        } catch (error) {
            console.error('Error sending message:', error);
            result = { error: errorMessage(error) };
        }
        setWaiting((ids) => ids.filter((other) => other !== id));
        // The visitor may have opened another chat meanwhile, or deleted this one
        if (loadChats().some((chat) => chat.id === id)) {
            setChats(saveChat(id, [...earlier, { question, ...result }]));
        }
    };

    const startNewChat = () => {
        openChat(null);
        setInput('');
        inputRef.current?.focus();
    };

    const handleSubmit = (e: FormEvent) => {
        e.preventDefault();
        ask(input);
    };

    useEffect(() => onChatsChangedInOtherTab(() => setChats(loadChats())), []);

    useEffect(() => {
        lastTurnRef.current?.scrollIntoView({ block: 'start' });
    }, [openChatId, turns.length, lastTurn?.answer, lastTurn?.error]);

    return (
        <div className="flex h-[100dvh] flex-col">
            <Header
                onNewChat={turns.length > 0 ? startNewChat : undefined}
                onOpenHistory={chats.length > 0 ? () => setShowHistory(true) : undefined}
            />
            {showHistory && (
                <HistoryPanel
                    chats={chats}
                    openChatId={openChatId}
                    onOpen={(id) => {
                        openChat(id);
                        setShowHistory(false);
                    }}
                    onDelete={(id) => setChats(deleteChat(id))}
                    onDeleteAll={() => setChats(deleteAllChats())}
                    onClose={() => setShowHistory(false)}
                />
            )}

            <main className="flex-1 overflow-y-auto">
                <div className="mx-auto max-w-3xl px-4 sm:px-6">
                    {turns.length === 0 ? (
                        <Welcome onAsk={ask} />
                    ) : (
                        <ol aria-live="polite" className="pb-10">
                            {turns.map(({ question, answer, sources, error }, index) => {
                                const isLast = index === turns.length - 1;
                                const problem = error ?? (!answer && !(isLast && loading) ? INTERRUPTED : null);
                                return (
                                    <li key={index} ref={isLast ? lastTurnRef : undefined} className="space-y-5 pt-6">
                                        <p
                                            dir="auto"
                                            className="ml-auto w-fit max-w-[85%] break-words rounded-2xl rounded-br-sm bg-sky px-4 py-2.5"
                                        >
                                            {question}
                                        </p>
                                        {answer && <Answer text={answer} sources={sources ?? []} />}
                                        {problem && (
                                            <div role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-red-900">
                                                <p>{problem}</p>
                                                <button
                                                    type="button"
                                                    onClick={() => ask(question)}
                                                    className="mt-1 py-1 font-bold underline"
                                                >
                                                    Try again
                                                </button>
                                            </div>
                                        )}
                                        {!answer && !problem && (
                                            <p className="animate-pulse text-ink/70">Looking for the answer…</p>
                                        )}
                                    </li>
                                );
                            })}
                        </ol>
                    )}
                </div>
            </main>

            <footer className="border-t border-steel bg-white py-3">
                <form onSubmit={handleSubmit} className="mx-auto flex max-w-3xl gap-2 px-4 sm:px-6">
                    <input
                        ref={inputRef}
                        type="text"
                        dir="auto"
                        value={input}
                        onChange={(e) => setInput(e.target.value)}
                        maxLength={1000}
                        aria-label="Your question"
                        placeholder="Type your question"
                        className="h-12 min-w-0 flex-1 rounded-lg border border-ink/40 px-4 placeholder:text-ink/60"
                    />
                    <button
                        type="submit"
                        aria-label="Send question"
                        disabled={loading || !input.trim()}
                        className="flex size-12 shrink-0 items-center justify-center rounded-lg bg-ink text-white hover:bg-copper-dark disabled:bg-steel disabled:text-ink/50"
                    >
                        <PaperAirplaneIcon className="size-5" />
                    </button>
                </form>
                <p className="mx-auto mt-2 max-w-3xl px-4 text-xs sm:px-6 text-ink/70">
                    Student project, not an official UET service. AI can make mistakes, so confirm fees and dates
                    with the admissions office.
                </p>
            </footer>
        </div>
    );
};

export default Chat;
