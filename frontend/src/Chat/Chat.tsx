import { FC, FormEvent, useEffect, useRef, useState } from 'react';
import { PaperAirplaneIcon } from '@heroicons/react/24/solid';
import Header from '../Header';
import Answer from './Answer';
import Welcome from './Welcome';
import { askQuestion, errorMessage, Turn } from './api';

const Chat: FC = () => {
    const [turns, setTurns] = useState<Turn[]>([]);
    const [input, setInput] = useState('');
    const [loading, setLoading] = useState(false);
    const chatId = useRef(0); // changes on "New chat", so a late answer is not added to it
    const inputRef = useRef<HTMLInputElement>(null);
    const lastTurnRef = useRef<HTMLLIElement>(null);

    const ask = async (text: string) => {
        const question = text.trim();
        if (!question || loading) return;

        const id = chatId.current;
        const earlier = turns.filter((turn) => !turn.error);
        const finish = (result: Partial<Turn>) => {
            if (id !== chatId.current) return;
            setTurns([...earlier, { question, ...result }]);
            setLoading(false);
        };

        setTurns([...earlier, { question }]);
        setInput('');
        setLoading(true);
        try {
            finish(await askQuestion(question, earlier));
        } catch (error) {
            console.error('Error sending message:', error);
            finish({ error: errorMessage(error) });
        }
    };

    const startNewChat = () => {
        chatId.current += 1;
        setTurns([]);
        setInput('');
        setLoading(false);
        inputRef.current?.focus();
    };

    const handleSubmit = (e: FormEvent) => {
        e.preventDefault();
        ask(input);
    };

    useEffect(() => {
        lastTurnRef.current?.scrollIntoView({ block: 'start' });
    }, [turns]);

    return (
        <div className="flex h-[100dvh] flex-col">
            <Header onNewChat={turns.length > 0 ? startNewChat : undefined} />

            <main className="flex-1 overflow-y-auto">
                <div className="mx-auto max-w-3xl px-4 sm:px-6">
                    {turns.length === 0 ? (
                        <Welcome onAsk={ask} />
                    ) : (
                        <ol aria-live="polite" className="pb-10">
                            {turns.map((turn, index) => (
                                <li
                                    key={index}
                                    ref={index === turns.length - 1 ? lastTurnRef : undefined}
                                    className="space-y-5 pt-6"
                                >
                                    <p
                                        dir="auto"
                                        className="ml-auto w-fit max-w-[85%] break-words rounded-2xl rounded-br-sm bg-sky px-4 py-2.5"
                                    >
                                        {turn.question}
                                    </p>
                                    {turn.answer && (
                                        <Answer text={turn.answer} sources={turn.sources ?? []} />
                                    )}
                                    {turn.error && (
                                        <div role="alert" className="rounded-lg bg-red-50 px-4 py-3 text-red-900">
                                            <p>{turn.error}</p>
                                            <button
                                                type="button"
                                                onClick={() => ask(turn.question)}
                                                className="mt-1 py-1 font-bold underline"
                                            >
                                                Try again
                                            </button>
                                        </div>
                                    )}
                                    {!turn.answer && !turn.error && (
                                        <p className="animate-pulse text-ink/70">Checking the prospectus…</p>
                                    )}
                                </li>
                            ))}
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
