import { DollarSign, Phone, CalendarCheck2, TrendingDown } from "lucide-react";
import type { CostPerMeetingData, ServiceCostBreakdown } from "@/services/analytics";

interface Props {
  data: CostPerMeetingData;
}

// Industry SDR benchmark for comparison callout
const SDR_BENCHMARK_USD = 350;

const SERVICE_LABELS: Array<{ key: keyof Omit<ServiceCostBreakdown, "total_usd">; label: string; color: string }> = [
  { key: "elevenlabs_usd", label: "ElevenLabs TTS", color: "bg-violet-500/70" },
  { key: "openai_usd",     label: "OpenAI GPT-4o",  color: "bg-sky-500/70"    },
  { key: "twilio_usd",     label: "Twilio PSTN",    color: "bg-amber-500/70"  },
  { key: "deepgram_usd",   label: "Deepgram STT",   color: "bg-emerald-500/70"},
  { key: "livekit_usd",    label: "LiveKit",        color: "bg-rose-500/70"   },
];

function fmt(n: number) {
  return `$${n.toFixed(2)}`;
}

function fmtUsd(n: number) {
  if (n >= 1000) return `$${(n / 1000).toFixed(2)}k`;
  return `$${n.toFixed(2)}`;
}

export default function CostAnalytics({ data }: Props) {
  const {
    meetings_booked,
    total_calls,
    total_cost_usd,
    cost_per_meeting_usd,
    breakdown,
    by_campaign,
    daily,
  } = data;

  const saving = SDR_BENCHMARK_USD - cost_per_meeting_usd;
  const savingPct = cost_per_meeting_usd > 0
    ? Math.round((saving / SDR_BENCHMARK_USD) * 100)
    : 0;

  const maxDailyCost = Math.max(...daily.map((d) => d.total_cost_usd), 1);
  const maxDailyMeetings = Math.max(...daily.map((d) => d.meetings), 1);

  const orgCpm = cost_per_meeting_usd;

  return (
    <div className="space-y-5">

      {/* KPI row */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3">
        {[
          {
            label: "Cost / Meeting",
            value: fmt(cost_per_meeting_usd),
            icon: DollarSign,
            color: "text-violet-300 bg-violet-500/10 border-violet-500/20",
            sub: `vs. ~$${SDR_BENCHMARK_USD} SDR benchmark`,
          },
          {
            label: "Total AI Spend",
            value: fmtUsd(total_cost_usd),
            icon: DollarSign,
            color: "text-sky-300 bg-sky-500/10 border-sky-500/20",
            sub: `across ${total_calls.toLocaleString()} calls`,
          },
          {
            label: "Meetings Booked",
            value: meetings_booked.toLocaleString(),
            icon: CalendarCheck2,
            color: "text-emerald-300 bg-emerald-500/10 border-emerald-500/20",
            sub: total_calls > 0
              ? `${((meetings_booked / total_calls) * 100).toFixed(1)}% call→meeting rate`
              : "no calls yet",
          },
          {
            label: "vs. SDR Benchmark",
            value: saving > 0 ? `${savingPct}% less` : "—",
            icon: TrendingDown,
            color: "text-teal-300 bg-teal-500/10 border-teal-500/20",
            sub: saving > 0 ? `${fmt(saving)} saved per meeting` : "",
          },
        ].map(({ label, value, icon: Icon, color, sub }) => (
          <div key={label} className="rounded-[10px] border border-white/[0.06] bg-white/[0.02] p-4">
            <div className={`h-8 w-8 rounded-[8px] border flex items-center justify-center ${color}`}>
              <Icon size={13} />
            </div>
            <div className="mt-3 text-[11px] text-white/45 uppercase tracking-wider">{label}</div>
            <div className="text-[22px] font-semibold text-white mt-0.5">{value}</div>
            {sub && <div className="text-[11px] text-white/35 mt-0.5">{sub}</div>}
          </div>
        ))}
      </div>

      {/* Benchmark callout */}
      {saving > 0 && (
        <div className="rounded-[10px] border border-teal-500/20 bg-teal-500/[0.06] px-4 py-3 flex items-center gap-3">
          <TrendingDown size={14} className="text-teal-300 shrink-0" />
          <p className="text-[12px] text-white/65">
            AI-driven outreach costs{" "}
            <span className="text-teal-300 font-medium">{fmt(cost_per_meeting_usd)}</span> per meeting booked —
            roughly{" "}
            <span className="text-teal-300 font-medium">{savingPct}% less</span> than a
            typical human SDR pipeline (~${SDR_BENCHMARK_USD}/meeting). Costs scale linearly with
            call volume; infrastructure is fixed.
          </p>
        </div>
      )}

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-4">

        {/* Service cost breakdown */}
        <div className="rounded-[12px] border border-white/[0.06] bg-white/[0.02] p-5">
          <h2 className="text-[14px] font-medium text-white">Cost by Service</h2>
          <p className="text-[12px] text-white/40">Share of total AI spend this period</p>

          <div className="mt-5 space-y-3">
            {SERVICE_LABELS.map(({ key, label, color }) => {
              const val = breakdown[key] as number;
              const pct = breakdown.total_usd > 0
                ? Math.round((val / breakdown.total_usd) * 100)
                : 0;
              return (
                <div key={key}>
                  <div className="flex items-center justify-between text-[12px] mb-1">
                    <span className="text-white/60 flex items-center gap-1.5">
                      <span className={`h-1.5 w-1.5 rounded-full ${color.replace("/70", "")}`} />
                      {label}
                    </span>
                    <span className="text-white/80 tabular-nums">{fmt(val)} <span className="text-white/35">({pct}%)</span></span>
                  </div>
                  <div className="h-1.5 w-full rounded-full bg-white/[0.05] overflow-hidden">
                    <div className={`h-full rounded-full ${color}`} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>

          <div className="mt-4 pt-4 border-t border-white/[0.04] flex justify-between text-[13px]">
            <span className="text-white/50">Total</span>
            <span className="text-white font-medium">{fmtUsd(breakdown.total_usd)}</span>
          </div>
        </div>

        {/* Daily spend + meetings */}
        <div className="lg:col-span-2 rounded-[12px] border border-white/[0.06] bg-white/[0.02] p-5">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-[14px] font-medium text-white">Daily Spend &amp; Meetings</h2>
              <p className="text-[12px] text-white/40">Cost bars (left) · meeting dots (right)</p>
            </div>
            <div className="flex items-center gap-3 text-[11px] text-white/50">
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-sm bg-violet-500/60" /> Daily spend
              </span>
              <span className="flex items-center gap-1.5">
                <span className="h-2 w-2 rounded-full bg-emerald-400" /> Meetings
              </span>
            </div>
          </div>

          <div className="mt-5 flex items-end gap-[3px] h-40">
            {daily.length === 0 ? (
              <p className="text-[12px] text-white/30 w-full text-center self-center">No data in selected period</p>
            ) : (
              daily.map((d) => (
                <div key={d.date} className="flex-1 flex flex-col items-center gap-1 min-w-0">
                  <div className="w-full flex flex-col items-center justify-end h-full gap-0.5 relative">
                    {/* Meeting dot above bar */}
                    {d.meetings > 0 && (
                      <div
                        className="absolute -top-2 h-2 w-2 rounded-full bg-emerald-400 shrink-0"
                        title={`${d.meetings} meeting${d.meetings > 1 ? "s" : ""}`}
                      />
                    )}
                    <div
                      className="w-full rounded-t-[2px] bg-violet-500/60"
                      style={{ height: `${(d.total_cost_usd / maxDailyCost) * 100}%` }}
                      title={`${d.date}: ${fmt(d.total_cost_usd)} · ${d.calls} calls`}
                    />
                  </div>
                  <span className="text-[9px] text-white/30 truncate max-w-full">
                    {d.date.slice(5)}
                  </span>
                </div>
              ))
            )}
          </div>
        </div>
      </div>

      {/* Per-campaign table */}
      <div className="rounded-[12px] border border-white/[0.06] bg-white/[0.02] overflow-hidden">
        <div className="px-5 py-4 border-b border-white/[0.04]">
          <h2 className="text-[14px] font-medium text-white">Cost Breakdown by Campaign</h2>
          <p className="text-[12px] text-white/40 mt-0.5">Sorted by total spend · green = below avg · red = above avg</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-[12px]">
            <thead>
              <tr className="border-b border-white/[0.04]">
                {["Campaign", "Calls", "Meetings", "Total Spend", "$/Meeting", "OpenAI", "ElevenLabs", "Twilio", "vs. Avg"].map((h, i) => (
                  <th
                    key={h}
                    className={`px-4 py-2.5 text-[11px] uppercase tracking-wide text-white/40 font-normal ${i > 0 ? "text-right" : "text-left"}`}
                  >
                    {h}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {by_campaign.length === 0 ? (
                <tr>
                  <td colSpan={9} className="text-center px-4 py-8 text-[12px] text-white/30">
                    No campaign data in selected period
                  </td>
                </tr>
              ) : (
                by_campaign.map((c) => {
                  const delta = c.cost_per_meeting_usd - orgCpm;
                  const isBetter = delta < -orgCpm * 0.1;
                  const isWorse = delta > orgCpm * 0.25;
                  return (
                    <tr key={c.campaign_id} className="border-b border-white/[0.03] hover:bg-white/[0.02] transition-colors">
                      <td className="px-4 py-3 text-white/80">
                        <div className="flex items-center gap-2">
                          <span
                            className={`h-1.5 w-1.5 rounded-full shrink-0 ${
                              isBetter ? "bg-emerald-400" : isWorse ? "bg-rose-400" : "bg-white/20"
                            }`}
                          />
                          {c.campaign_name}
                        </div>
                      </td>
                      <td className="px-4 py-3 text-right text-white/55 tabular-nums">{c.calls.toLocaleString()}</td>
                      <td className="px-4 py-3 text-right text-white/55 tabular-nums">{c.meetings_booked}</td>
                      <td className="px-4 py-3 text-right text-white/80 tabular-nums">{fmt(c.total_cost_usd)}</td>
                      <td className={`px-4 py-3 text-right font-medium tabular-nums ${
                        isBetter ? "text-emerald-400" : isWorse ? "text-rose-400" : "text-white"
                      }`}>
                        {c.meetings_booked > 0 ? fmt(c.cost_per_meeting_usd) : "—"}
                      </td>
                      <td className="px-4 py-3 text-right text-white/40 tabular-nums">{fmt(c.breakdown.openai_usd)}</td>
                      <td className="px-4 py-3 text-right text-white/40 tabular-nums">{fmt(c.breakdown.elevenlabs_usd)}</td>
                      <td className="px-4 py-3 text-right text-white/40 tabular-nums">{fmt(c.breakdown.twilio_usd)}</td>
                      <td className={`px-4 py-3 text-right tabular-nums text-[11px] ${
                        delta < 0 ? "text-emerald-400" : delta > 0 ? "text-rose-400" : "text-white/30"
                      }`}>
                        {c.meetings_booked > 0
                          ? `${delta >= 0 ? "+" : ""}${fmt(delta)}`
                          : "—"}
                      </td>
                    </tr>
                  );
                })
              )}
            </tbody>
          </table>
        </div>
      </div>

      {/* Pricing notes */}
      <div className="rounded-[10px] border border-white/[0.04] bg-white/[0.01] px-4 py-3">
        <div className="flex items-center gap-2 mb-2">
          <Phone size={12} className="text-white/30 shrink-0" />
          <span className="text-[11px] text-white/40 uppercase tracking-wide">Pricing assumptions (pilot rates)</span>
        </div>
        <div className="grid grid-cols-2 md:grid-cols-5 gap-2 text-[11px] text-white/40">
          {[
            ["OpenAI GPT-4o", "$0.005/1K in · $0.015/1K out"],
            ["ElevenLabs", "$0.30/1K chars (Starter)"],
            ["Deepgram", "$0.0043/min (Nova-2)"],
            ["LiveKit", "$0.002/participant-min"],
            ["Twilio", "$0.0085/min outbound US"],
          ].map(([svc, rate]) => (
            <div key={svc as string}>
              <div className="text-white/55">{svc}</div>
              <div>{rate}</div>
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
