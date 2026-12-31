import { FC } from 'react';
import Markdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import { Source } from './api';

interface Props {
    text: string;
    sources: Source[];
}

const Answer: FC<Props> = ({ text, sources }) => (
    <div>
        <div className="answer" dir="auto">
            <Markdown
                remarkPlugins={[remarkGfm]}
                components={{
                    // Wide fee tables scroll inside the answer instead of stretching the page
                    table: ({ children }) => (
                        <div className="overflow-x-auto">
                            <table>{children}</table>
                        </div>
                    ),
                    a: ({ href, children }) => (
                        <a href={href} target="_blank" rel="noreferrer">
                            {children}
                        </a>
                    )
                }}
            >
                {text}
            </Markdown>
        </div>
        {sources.length > 0 && (
            <ul className="mt-3 border-l-2 border-copper pl-3 text-sm text-ink/70">
                {sources.map(({ source, page, url }) => {
                    const label = page ? `${source}, PDF page ${page}` : source;
                    return (
                        <li key={label} className="py-0.5">
                            {url ? (
                                <a
                                    href={url}
                                    target="_blank"
                                    rel="noreferrer"
                                    className="underline underline-offset-2 hover:text-copper-dark"
                                >
                                    {label}
                                </a>
                            ) : (
                                label
                            )}
                        </li>
                    );
                })}
            </ul>
        )}
    </div>
);

export default Answer;
