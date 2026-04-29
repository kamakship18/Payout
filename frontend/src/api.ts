const API_URL = import.meta.env.VITE_API_URL || 'http://localhost:8000/api';

async function parseError(response: Response): Promise<string> {
    const ct = response.headers.get('content-type') ?? '';
    if (ct.includes('application/json')) {
        const data = await response.json().catch(() => null);
        if (data?.detail) return String(data.detail);
        if (data?.error) return String(data.error);
    }
    if (response.status === 404) return 'Not found — check the merchant ID exists in the DB.';
    return `Request failed (HTTP ${response.status})`;
}

export interface Merchant {
    id: number;
    name: string;
    created_at: string;
}

export interface Balance {
    available_paise: number;
    held_paise: number;
}

export interface Payout {
    id: number;
    merchant: number;
    amount_paise: number;
    status: 'pending' | 'processing' | 'completed' | 'failed';
    retry_count: number;
    created_at: string;
    updated_at: string;
}

export interface PaginatedPayouts {
    count: number;
    next: string | null;
    previous: string | null;
    results: Payout[];
}

export async function fetchMerchants(): Promise<Merchant[]> {
    const res = await fetch(`${API_URL}/merchants/`);
    if (!res.ok) throw new Error(await parseError(res));
    const data = await res.json();
    // DRF pagination or plain list
    return data.results ?? data;
}

export async function fetchBalance(merchantId: number): Promise<Balance> {
    const res = await fetch(`${API_URL}/balance/?merchant_id=${merchantId}`);
    if (!res.ok) throw new Error(await parseError(res));
    return res.json();
}

export async function fetchPayouts(merchantId: number): Promise<PaginatedPayouts> {
    const res = await fetch(`${API_URL}/payouts/?merchant_id=${merchantId}`);
    if (!res.ok) throw new Error(await parseError(res));
    return res.json();
}

export async function createPayout(
    merchantId: number,
    amountPaise: number,
    idempotencyKey: string,
): Promise<Payout> {
    const res = await fetch(`${API_URL}/payouts/`, {
        method: 'POST',
        headers: {
            'Content-Type': 'application/json',
            'Idempotency-Key': idempotencyKey,
        },
        body: JSON.stringify({ merchant_id: merchantId, amount_paise: amountPaise }),
    });
    if (!res.ok) throw new Error(await parseError(res));
    return res.json();
}
