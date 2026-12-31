import axios from 'axios';

const API_URL = import.meta.env.VITE_API_URL ?? 'http://127.0.0.1:8000';
const HISTORY_TURNS = 5; // the backend accepts at most 10 messages

export interface Source {
    source: string;
    page: number | null; // null for images and web pages
    url?: string | null;
}

export interface Turn {
    question: string;
    answer?: string;
    sources?: Source[];
    error?: string;
}

export async function askQuestion(question: string, earlier: Turn[]) {
    const history = earlier
        .filter((turn) => turn.answer)
        .slice(-HISTORY_TURNS)
        .flatMap((turn) => [
            { role: 'user', text: turn.question },
            { role: 'model', text: turn.answer!.slice(0, 8000) }
        ]);
    const { data } = await axios.post<{ answer: string; sources: Source[] }>(
        `${API_URL}/llm_on_cpu`,
        { prompt: question, history },
        { timeout: 90_000 }
    );
    return data;
}

export function errorMessage(error: unknown) {
    if (axios.isAxiosError(error)) {
        if (error.response?.status === 429)
            return 'The chatbot has reached its question limit for now. Wait a minute, then try again.';
        if (!error.response)
            return 'Could not reach the chatbot. It may still be starting up, or your internet may be down. Please try again.';
    }
    return 'The chatbot could not answer this time. Please try again.';
}
