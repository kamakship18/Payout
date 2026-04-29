import { useState, useEffect, useCallback, useRef } from 'react';
import {
    fetchMerchants,
    fetchBalance,
    fetchPayouts,
    createPayout,
    type Merchant,
    type Balance,
    type Payout,
} from './api';

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------
const fmt = (paise: number) =>
    new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR' }).format(paise / 100);

const STATUS_STYLES: Record<string, string> = {
    pending:    'bg-yellow-100 text-yellow-800',
    processing: 'bg-blue-100 text-blue-800',
    completed:  'bg-green-100 text-green-800',
    failed:     'bg-red-100 text-red-800',
};

// Polling is active whenever any payout is pending or processing.
const needsPolling = (payouts: Payout[]) =>
    payouts.some(p => p.status === 'pending' || p.status === 'processing');

// ---------------------------------------------------------------------------
// App
// ---------------------------------------------------------------------------
export default function App() {
    const [merchants, setMerchants] = useState<Merchant[]>([]);
    const [merchantId, setMerchantId] = useState<number | null>(null);
    const [balance, setBalance] = useState<Balance | null>(null);
    const [payouts, setPayouts] = useState<Payout[]>([]);
    const [loadingData, setLoadingData] = useState(false);
    const [error, setError] = useState('');

    // Payout form
    const [amountRupees, setAmountRupees] = useState('');
    const [submitting, setSubmitting] = useState(false);
    const [successMsg, setSuccessMsg] = useState('');

    const pollRef = useRef<ReturnType<typeof setInterval> | null>(null);

    // ------------------------------------------------------------------
    // Load merchants once on mount
    // ------------------------------------------------------------------
    useEffect(() => {
        fetchMerchants()
            .then(list => {
                setMerchants(list);
                if (list.length > 0) setMerchantId(list[0].id);
            })
            .catch(e => setError(e.message));
    }, []);

    // ------------------------------------------------------------------
    // Fetch balance + payouts for selected merchant
    // ------------------------------------------------------------------
    const refresh = useCallback(async (mId: number) => {
        try {
            setError('');
            const [bal, pag] = await Promise.all([
                fetchBalance(mId),
                fetchPayouts(mId),
            ]);
            setBalance(bal);
            const list = pag.results ?? (pag as unknown as Payout[]);
            setPayouts(list);
        } catch (e: unknown) {
            setBalance(null);
            setPayouts([]);
            setError(e instanceof Error ? e.message : 'Failed to load data');
        }
    }, []);

    // Initial load when merchant selected
    useEffect(() => {
        if (merchantId === null) return;
        setLoadingData(true);
        refresh(merchantId).finally(() => setLoadingData(false));
    }, [merchantId, refresh]);

    // Auto-poll every 3 s while there are in-flight payouts
    useEffect(() => {
        if (merchantId === null) return;
        if (needsPolling(payouts)) {
            if (!pollRef.current) {
                pollRef.current = setInterval(() => refresh(merchantId), 3000);
            }
        } else {
            if (pollRef.current) {
                clearInterval(pollRef.current);
                pollRef.current = null;
            }
        }
        return () => {
            if (pollRef.current) {
                clearInterval(pollRef.current);
                pollRef.current = null;
            }
        };
    }, [payouts, merchantId, refresh]);

    // ------------------------------------------------------------------
    // Submit payout
    // ------------------------------------------------------------------
    const handleSubmit = async (e: React.FormEvent) => {
        e.preventDefault();
        if (!merchantId) return;
        const rupees = parseFloat(amountRupees);
        if (!amountRupees || isNaN(rupees) || rupees <= 0) {
            setError('Enter a valid positive amount in ₹');
            return;
        }
        const amountPaise = Math.round(rupees * 100);
        const idempotencyKey = crypto.randomUUID();

        setSubmitting(true);
        setError('');
        setSuccessMsg('');
        try {
            await createPayout(merchantId, amountPaise, idempotencyKey);
            setAmountRupees('');
            setSuccessMsg(`Payout of ${fmt(amountPaise)} submitted!`);
            await refresh(merchantId);
        } catch (e: unknown) {
            setError(e instanceof Error ? e.message : 'Failed to create payout');
        } finally {
            setSubmitting(false);
        }
    };

    // ------------------------------------------------------------------
    // Render helpers
    // ------------------------------------------------------------------
    const activeMerchant = merchants.find(m => m.id === merchantId);

    return (
        <div className="min-h-screen bg-gray-50 font-sans">
            {/* ── Topbar ─────────────────────────────────────────────── */}
            <header className="bg-white border-b border-gray-200 px-6 py-4 flex items-center justify-between shadow-sm">
                <div className="flex items-center gap-3">
                    <div className="h-8 w-8 rounded-lg bg-blue-600 flex items-center justify-center">
                        <span className="text-white font-bold text-sm">₹</span>
                    </div>
                    <h1 className="text-xl font-bold text-gray-900">Payout Engine</h1>
                </div>

                {/* Merchant selector */}
                <div className="flex items-center gap-2">
                    <label className="text-sm text-gray-500 font-medium">Merchant:</label>
                    {merchants.length === 0 ? (
                        <span className="text-sm text-gray-400 italic">loading…</span>
                    ) : (
                        <select
                            value={merchantId ?? ''}
                            onChange={e => setMerchantId(Number(e.target.value))}
                            className="text-sm border border-gray-300 rounded-lg px-3 py-1.5 focus:ring-2 focus:ring-blue-500 focus:outline-none bg-white"
                        >
                            {merchants.map(m => (
                                <option key={m.id} value={m.id}>
                                    #{m.id} — {m.name}
                                </option>
                            ))}
                        </select>
                    )}
                    <button
                        onClick={() => merchantId && refresh(merchantId)}
                        disabled={loadingData}
                        className="text-sm px-3 py-1.5 bg-gray-100 hover:bg-gray-200 rounded-lg text-gray-600 transition disabled:opacity-40"
                    >
                        {loadingData ? '…' : '↻ Refresh'}
                    </button>
                </div>
            </header>

            <main className="max-w-5xl mx-auto p-6 space-y-6">

                {/* ── Alerts ─────────────────────────────────────────── */}
                {error && (
                    <div className="bg-red-50 border-l-4 border-red-500 p-4 rounded-r text-red-700 text-sm flex justify-between">
                        <span><strong>Error:</strong> {error}</span>
                        <button onClick={() => setError('')} className="ml-4 font-bold opacity-60 hover:opacity-100">✕</button>
                    </div>
                )}
                {successMsg && (
                    <div className="bg-green-50 border-l-4 border-green-500 p-4 rounded-r text-green-700 text-sm flex justify-between">
                        <span>{successMsg}</span>
                        <button onClick={() => setSuccessMsg('')} className="ml-4 font-bold opacity-60 hover:opacity-100">✕</button>
                    </div>
                )}

                {/* ── Balance cards ───────────────────────────────────── */}
                <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <BalanceCard
                        label="Available Balance"
                        value={balance ? fmt(balance.available_paise) : '—'}
                        sub={balance ? `${balance.available_paise.toLocaleString()} paise` : ''}
                        color="green"
                    />
                    <BalanceCard
                        label="Held (Pending / Processing)"
                        value={balance ? fmt(balance.held_paise) : '—'}
                        sub={balance ? `${balance.held_paise.toLocaleString()} paise` : ''}
                        color="yellow"
                    />
                    <BalanceCard
                        label="Merchant"
                        value={activeMerchant?.name ?? '—'}
                        sub={activeMerchant ? `ID: ${activeMerchant.id}` : ''}
                        color="blue"
                    />
                </div>

                {/* ── Body: form + table ─────────────────────────────── */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-6">

                    {/* Payout form */}
                    <div className="md:col-span-1">
                        <form
                            onSubmit={handleSubmit}
                            className="bg-white rounded-xl border border-gray-200 shadow-sm p-6 space-y-4"
                        >
                            <h2 className="font-semibold text-gray-800 text-lg">Create Payout</h2>
                            <div>
                                <label className="block text-sm font-medium text-gray-700 mb-1">
                                    Amount (₹)
                                </label>
                                <div className="relative">
                                    <span className="absolute left-3 top-2.5 text-gray-400 text-sm">₹</span>
                                    <input
                                        type="number"
                                        step="0.01"
                                        min="0.01"
                                        value={amountRupees}
                                        onChange={e => setAmountRupees(e.target.value)}
                                        placeholder="100.00"
                                        required
                                        className="w-full pl-7 pr-4 py-2 border border-gray-300 rounded-lg text-sm focus:ring-2 focus:ring-blue-500 focus:border-blue-500 outline-none"
                                    />
                                </div>
                                <p className="text-xs text-gray-400 mt-1">Converted to integer paise internally.</p>
                            </div>
                            <button
                                type="submit"
                                disabled={submitting || !merchantId}
                                className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-50 disabled:cursor-not-allowed text-white font-medium py-2 rounded-lg text-sm transition"
                            >
                                {submitting ? 'Submitting…' : 'Send Payout'}
                            </button>
                        </form>

                        {/* Legend */}
                        <div className="mt-4 bg-white rounded-xl border border-gray-200 shadow-sm p-4 text-xs text-gray-500 space-y-1">
                            <p className="font-semibold text-gray-700 mb-2">Simulation (bank outcomes)</p>
                            <p><span className="inline-block w-3 h-3 rounded-full bg-green-400 mr-1"></span>70 % — Success</p>
                            <p><span className="inline-block w-3 h-3 rounded-full bg-red-400 mr-1"></span>20 % — Failure + refund</p>
                            <p><span className="inline-block w-3 h-3 rounded-full bg-blue-400 mr-1"></span>10 % — Stuck → retry (max 3)</p>
                            <p className="text-gray-400 pt-1 italic">Auto-polls every 3 s while payouts are in-flight.</p>
                        </div>
                    </div>

                    {/* Payout history table */}
                    <div className="md:col-span-2">
                        <div className="bg-white rounded-xl border border-gray-200 shadow-sm overflow-hidden">
                            <div className="px-6 py-4 border-b border-gray-100 flex items-center justify-between">
                                <h2 className="font-semibold text-gray-800 text-lg">Recent Payouts</h2>
                                {needsPolling(payouts) && (
                                    <span className="text-xs text-blue-600 animate-pulse font-medium">● Live</span>
                                )}
                            </div>
                            <div className="overflow-x-auto">
                                <table className="w-full text-sm text-left text-gray-600">
                                    <thead className="text-xs text-gray-500 uppercase bg-gray-50 border-b border-gray-100">
                                        <tr>
                                            <th className="px-4 py-3">ID</th>
                                            <th className="px-4 py-3">Amount</th>
                                            <th className="px-4 py-3">Status</th>
                                            <th className="px-4 py-3">Retries</th>
                                            <th className="px-4 py-3">Last updated</th>
                                        </tr>
                                    </thead>
                                    <tbody className="divide-y divide-gray-100">
                                        {payouts.length === 0 ? (
                                            <tr>
                                                <td colSpan={5} className="px-4 py-10 text-center text-gray-400">
                                                    {loadingData ? 'Loading…' : 'No payouts yet. Create one →'}
                                                </td>
                                            </tr>
                                        ) : (
                                            payouts.map(p => (
                                                <tr key={p.id} className="hover:bg-gray-50 transition">
                                                    <td className="px-4 py-3 font-mono text-xs text-gray-400">{p.id}</td>
                                                    <td className="px-4 py-3 font-semibold text-gray-900">{fmt(p.amount_paise)}</td>
                                                    <td className="px-4 py-3">
                                                        <span className={`px-2.5 py-1 rounded-full text-xs font-semibold ${STATUS_STYLES[p.status] ?? ''}`}>
                                                            {p.status.toUpperCase()}
                                                        </span>
                                                    </td>
                                                    <td className="px-4 py-3 text-center text-gray-500">{p.retry_count}</td>
                                                    <td className="px-4 py-3 text-xs text-gray-400 whitespace-nowrap">
                                                        {new Date(p.updated_at).toLocaleString()}
                                                    </td>
                                                </tr>
                                            ))
                                        )}
                                    </tbody>
                                </table>
                            </div>
                        </div>
                    </div>
                </div>
            </main>
        </div>
    );
}

// ---------------------------------------------------------------------------
// Balance card
// ---------------------------------------------------------------------------
function BalanceCard({
    label,
    value,
    sub,
    color,
}: {
    label: string;
    value: string;
    sub: string;
    color: 'green' | 'yellow' | 'blue';
}) {
    const border = { green: 'border-green-400', yellow: 'border-yellow-400', blue: 'border-blue-400' }[color];
    const text   = { green: 'text-green-700',   yellow: 'text-yellow-700',   blue: 'text-blue-700'   }[color];
    return (
        <div className={`bg-white rounded-xl border-l-4 ${border} border border-gray-200 shadow-sm p-5`}>
            <p className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-1">{label}</p>
            <p className={`text-2xl font-bold ${text}`}>{value}</p>
            {sub && <p className="text-xs text-gray-400 mt-0.5">{sub}</p>}
        </div>
    );
}
