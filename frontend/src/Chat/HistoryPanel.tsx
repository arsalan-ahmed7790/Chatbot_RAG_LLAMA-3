import { FC, useEffect, useRef, useState } from 'react';
import { TrashIcon, XMarkIcon } from '@heroicons/react/24/outline';
import { SavedChat } from './history';

interface Props {
    chats: SavedChat[];
    openChatId: string | null;
    onOpen: (id: string) => void;
    onDelete: (id: string) => void;
    onDeleteAll: () => void;
    onClose: () => void;
}

const ALL = 'all';

const formatDate = (time: number) =>
    new Date(time).toLocaleString(undefined, { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit' });

const ConfirmDelete: FC<{ question: string; onYes: () => void; onNo: () => void }> = ({ question, onYes, onNo }) => (
    <div role="group" aria-label={question} className="flex items-center gap-2 bg-red-50 px-4 py-2 text-red-900">
        <span className="mr-auto text-sm">{question}</span>
        <button type="button" onClick={onYes} className="h-10 rounded-lg bg-red-800 px-3 text-sm font-bold text-white">
            Delete
        </button>
        <button type="button" autoFocus onClick={onNo} className="h-10 px-2 text-sm font-bold underline">
            Cancel
        </button>
    </div>
);

const HistoryPanel: FC<Props> = ({ chats, openChatId, onOpen, onDelete, onDeleteAll, onClose }) => {
    const dialogRef = useRef<HTMLDialogElement>(null);
    const [confirming, setConfirming] = useState<string | null>(null);

    useEffect(() => {
        const dialog = dialogRef.current;
        dialog?.showModal();
        return () => dialog?.close();
    }, []);

    return (
        <dialog
            ref={dialogRef}
            aria-labelledby="history-title"
            onCancel={(e) => {
                e.preventDefault();
                onClose();
            }}
            // Only a click on the dark area next to the panel has the dialog itself as its target
            onClick={(e) => e.target === e.currentTarget && onClose()}
            className="m-0 ml-auto h-[100dvh] max-h-none w-[min(24rem,90vw)] max-w-none bg-white p-0 text-ink backdrop:bg-ink/50"
        >
            <div className="flex h-full flex-col">
                <div className="flex h-16 shrink-0 items-center justify-between border-b border-steel pl-4 pr-2">
                    <h2 id="history-title" className="font-bold">
                        Your chats
                    </h2>
                    <button
                        type="button"
                        aria-label="Close history"
                        onClick={onClose}
                        className="flex size-11 items-center justify-center rounded-lg hover:bg-steel/40"
                    >
                        <XMarkIcon className="size-6" />
                    </button>
                </div>

                {chats.length === 0 ? (
                    <p className="flex-1 px-4 py-6 text-ink/70">No saved chats. Ask a question and it will be saved here.</p>
                ) : (
                    <ul className="flex-1 overflow-y-auto">
                        {chats.map(({ id, updatedAt, turns }) => (
                            <li key={id} className="border-b border-steel">
                                {confirming === id ? (
                                    <ConfirmDelete
                                        question="Delete this chat?"
                                        onYes={() => {
                                            setConfirming(null);
                                            onDelete(id);
                                        }}
                                        onNo={() => setConfirming(null)}
                                    />
                                ) : (
                                    <div className={`flex items-center pr-2 ${id === openChatId ? 'bg-sky' : 'hover:bg-steel/20'}`}>
                                        <button
                                            type="button"
                                            aria-current={id === openChatId || undefined}
                                            onClick={() => onOpen(id)}
                                            className="min-w-0 flex-1 px-4 py-3 text-start outline-offset-[-2px]"
                                        >
                                            <span dir="auto" className="block truncate">
                                                {turns[0].question}
                                            </span>
                                            <span className="text-xs text-ink/70">{formatDate(updatedAt)}</span>
                                        </button>
                                        <button
                                            type="button"
                                            aria-label={`Delete chat: ${turns[0].question}`}
                                            onClick={() => setConfirming(id)}
                                            className="flex size-11 shrink-0 items-center justify-center rounded-lg text-ink/70 hover:bg-red-50 hover:text-red-900"
                                        >
                                            <TrashIcon className="size-5" />
                                        </button>
                                    </div>
                                )}
                            </li>
                        ))}
                    </ul>
                )}

                <div className="shrink-0 border-t border-steel">
                    <p className="px-4 pt-3 text-xs text-ink/70">
                        Chats are saved only in this browser. On a shared computer, delete them when you finish.
                    </p>
                    {confirming === ALL ? (
                        <div className="pt-3">
                            <ConfirmDelete
                                question="Delete all chats?"
                                onYes={() => {
                                    setConfirming(null);
                                    onDeleteAll();
                                }}
                                onNo={() => setConfirming(null)}
                            />
                        </div>
                    ) : (
                        <button
                            type="button"
                            disabled={chats.length === 0}
                            onClick={() => setConfirming(ALL)}
                            className="px-4 py-3 text-sm font-bold text-red-900 underline disabled:text-ink/50 disabled:no-underline"
                        >
                            Delete all chats
                        </button>
                    )}
                </div>
            </div>
        </dialog>
    );
};

export default HistoryPanel;
