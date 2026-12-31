import { FC } from 'react';
import { ClockIcon, PencilSquareIcon } from '@heroicons/react/24/outline';
import Logo from './assets/images/logo.png';

interface Props {
    onNewChat?: () => void;
    onOpenHistory?: () => void;
}

const BUTTON =
    'flex h-11 min-w-11 shrink-0 items-center justify-center gap-2 rounded-lg border border-ink/40 text-sm font-bold hover:bg-steel/40 sm:px-4';

const Header: FC<Props> = ({ onNewChat, onOpenHistory }) => (
    <header className="border-b border-steel bg-white">
        <div className="mx-auto flex h-16 max-w-3xl items-center gap-2 px-4 sm:px-6">
            <img src={Logo} className="mr-1 size-11" alt="" />
            <span className="mr-auto font-bold leading-tight">UET Peshawar Chatbot</span>
            {onOpenHistory && (
                <button type="button" aria-label="History" onClick={onOpenHistory} className={BUTTON}>
                    <ClockIcon className="size-5" />
                    <span className="hidden sm:inline">History</span>
                </button>
            )}
            {onNewChat && (
                <button type="button" aria-label="New chat" onClick={onNewChat} className={BUTTON}>
                    <PencilSquareIcon className="size-5" />
                    <span className="hidden sm:inline">New chat</span>
                </button>
            )}
        </div>
    </header>
);

export default Header;
