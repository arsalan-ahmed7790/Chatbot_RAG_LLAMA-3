import { FC } from 'react';
import Logo from './assets/images/logo.png';

const Header: FC<{ onNewChat?: () => void }> = ({ onNewChat }) => (
    <header className="border-b border-steel bg-white">
        <div className="mx-auto flex h-16 max-w-3xl items-center gap-3 px-4 sm:px-6">
            <img src={Logo} className="size-11" alt="" />
            <span className="font-bold">UET Peshawar Chatbot</span>
            {onNewChat && (
                <button
                    type="button"
                    onClick={onNewChat}
                    className="ml-auto h-10 shrink-0 rounded-lg border border-ink/40 px-4 text-sm font-bold hover:bg-steel/40"
                >
                    New chat
                </button>
            )}
        </div>
    </header>
);

export default Header;
