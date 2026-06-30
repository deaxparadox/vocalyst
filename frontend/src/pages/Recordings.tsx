import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  Clock,
  Loader2,
  Mic,
  Pause,
  Play,
  RefreshCw,
  Search,
  Volume2,
  X,
} from "lucide-react";
import { toast } from "sonner";

import AppLayout from "@/components/layout/AppLayout";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { cn, parseUtcDate } from "@/lib/utils";
import {
  fetchRecordingBlob,
  listRecordings,
  type TelephonyCall,
} from "@/services/telephony";

// ---------------------------------------------------------------------------
// Helpers
// ---------------------------------------------------------------------------

function formatDuration(sec: number | null): string {
  if (sec == null || sec <= 0) return "—";
  const m = Math.floor(sec / 60);
  const s = sec % 60;
  if (m === 0) return `${s}s`;
  return `${m}m ${s.toString().padStart(2, "0")}s`;
}

function formatDate(iso: string | null): string {
  if (!iso) return "—";
  const d = parseUtcDate(iso);
  if (isNaN(d.getTime())) return "—";
  return d.toLocaleDateString(undefined, {
    month: "short",
    day: "numeric",
    year: "numeric",
  });
}

function formatTime(iso: string | null): string {
  if (!iso) return "";
  const d = parseUtcDate(iso);
  if (isNaN(d.getTime())) return "";
  return d.toLocaleTimeString(undefined, { hour: "2-digit", minute: "2-digit" });
}

type RecStatus = "completed" | "failed" | "busy" | "no-answer" | "canceled" | string;

const STATUS_STYLES: Record<string, { label: string; className: string }> = {
  completed: {
    label: "Completed",
    className: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300 border-emerald-500/20",
  },
  failed: {
    label: "Failed",
    className: "bg-red-500/10 text-red-700 dark:text-red-300 border-red-500/20",
  },
  busy: {
    label: "Busy",
    className: "bg-amber-500/10 text-amber-700 dark:text-amber-300 border-amber-500/20",
  },
  "no-answer": {
    label: "No Answer",
    className: "bg-orange-500/10 text-orange-700 dark:text-orange-300 border-orange-500/20",
  },
  canceled: {
    label: "Canceled",
    className: "bg-white/[0.06] text-white/50 border-white/[0.08]",
  },
};

function StatusBadge({ status }: { status: RecStatus }) {
  const s = STATUS_STYLES[status] ?? {
    label: status,
    className: "bg-white/[0.06] text-white/50 border-white/[0.08]",
  };
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-[11px] font-medium",
        s.className
      )}
    >
      {s.label}
    </span>
  );
}

// ---------------------------------------------------------------------------
// Audio Player
// ---------------------------------------------------------------------------

type PlayerState = "idle" | "loading" | "playing" | "paused" | "error";

function AudioPlayer({
  call,
  onClose,
}: {
  call: TelephonyCall;
  onClose: () => void;
}) {
  const audioRef = useRef<HTMLAudioElement | null>(null);
  const [playerState, setPlayerState] = useState<PlayerState>("loading");
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [volume, setVolume] = useState(1);
  const [blobUrl, setBlobUrl] = useState<string | null>(null);
  const [loadError, setLoadError] = useState<string | null>(null);

  // Fetch audio as a blob through the authenticated API proxy (avoids S3 CORS).
  useEffect(() => {
    let cancelled = false;
    let objectUrl: string | null = null;

    setPlayerState("loading");
    setBlobUrl(null);
    setLoadError(null);
    setCurrentTime(0);
    setDuration(0);

    fetchRecordingBlob(call.id)
      .then((url) => {
        if (cancelled) {
          URL.revokeObjectURL(url);
          return;
        }
        objectUrl = url;
        setBlobUrl(url);
      })
      .catch((err: Error) => {
        if (!cancelled) {
          setLoadError(err.message ?? "Failed to load recording");
          setPlayerState("error");
        }
      });

    return () => {
      cancelled = true;
      if (objectUrl) URL.revokeObjectURL(objectUrl);
    };
  }, [call.id]);

  // Wire up audio element when blob URL is ready.
  useEffect(() => {
    const audio = audioRef.current;
    if (!audio || !blobUrl) return;

    audio.src = blobUrl;
    audio.volume = volume;

    const onReady = () => {
      setDuration(audio.duration || 0);
      setPlayerState("paused");
      audio.play().then(() => setPlayerState("playing")).catch(() => {});
    };
    const onTimeUpdate = () => setCurrentTime(audio.currentTime);
    const onEnded = () => setPlayerState("paused");
    const onError = () => setPlayerState("error");

    audio.addEventListener("loadedmetadata", onReady);
    audio.addEventListener("timeupdate", onTimeUpdate);
    audio.addEventListener("ended", onEnded);
    audio.addEventListener("error", onError);
    audio.load();

    return () => {
      audio.removeEventListener("loadedmetadata", onReady);
      audio.removeEventListener("timeupdate", onTimeUpdate);
      audio.removeEventListener("ended", onEnded);
      audio.removeEventListener("error", onError);
      audio.pause();
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [blobUrl]);

  function togglePlay() {
    const audio = audioRef.current;
    if (!audio) return;
    if (playerState === "playing") {
      audio.pause();
      setPlayerState("paused");
    } else {
      audio.play().then(() => setPlayerState("playing")).catch(() => {});
    }
  }

  function seek(e: React.ChangeEvent<HTMLInputElement>) {
    const audio = audioRef.current;
    if (!audio) return;
    const t = parseFloat(e.target.value);
    audio.currentTime = t;
    setCurrentTime(t);
  }

  function changeVolume(e: React.ChangeEvent<HTMLInputElement>) {
    const v = parseFloat(e.target.value);
    setVolume(v);
    if (audioRef.current) audioRef.current.volume = v;
  }

  function fmtSecs(s: number) {
    const m = Math.floor(s / 60);
    const sec = Math.floor(s % 60);
    return `${m}:${sec.toString().padStart(2, "0")}`;
  }

  const progress = duration > 0 ? (currentTime / duration) * 100 : 0;
  const contactName = call.lead_name || call.to_number || "Unknown";

  return (
    <div className="fixed bottom-0 left-0 right-0 z-50 bg-[#0e0e14] border-t border-white/[0.07] px-4 py-3 lg:left-[232px]">
      <audio ref={audioRef} preload="metadata" className="hidden" />
      <div className="max-w-4xl mx-auto flex items-center gap-4">
        {/* Contact info */}
        <div className="flex items-center gap-2.5 min-w-0 flex-shrink-0 w-40">
          <div className="size-8 rounded-full bg-violet-500/15 flex items-center justify-center flex-shrink-0">
            <Mic size={13} className="text-violet-600 dark:text-violet-300" />
          </div>
          <div className="min-w-0">
            <p className="text-[12px] font-medium text-white truncate">{contactName}</p>
            <p className="text-[11px] text-white/35 truncate">
              {formatDate(call.recording_uploaded_at ?? call.ended_at)}
            </p>
          </div>
        </div>

        {/* Controls */}
        <div className="flex items-center gap-3 flex-1 min-w-0">
          <button
            onClick={togglePlay}
            disabled={playerState === "loading" || playerState === "error"}
            className="size-8 rounded-full bg-violet-600 hover:bg-violet-500 disabled:bg-white/10 flex items-center justify-center flex-shrink-0 transition-colors"
          >
            {playerState === "loading" ? (
              <Loader2 size={14} className="animate-spin text-white" />
            ) : playerState === "playing" ? (
              <Pause size={14} className="text-white" />
            ) : playerState === "error" ? (
              <X size={14} className="text-white/50" />
            ) : (
              <Play size={14} className="text-white ml-0.5" />
            )}
          </button>

          {/* Scrubber */}
          <div className="flex items-center gap-2 flex-1 min-w-0">
            <span className="text-[11px] text-white/40 tabular-nums w-9 text-right flex-shrink-0">
              {fmtSecs(currentTime)}
            </span>
            <div className="relative flex-1 h-1.5 bg-white/[0.08] rounded-full overflow-hidden">
              <div
                className="absolute inset-y-0 left-0 bg-violet-500 rounded-full transition-none"
                style={{ width: `${progress}%` }}
              />
              <input
                type="range"
                min={0}
                max={duration || 100}
                step={0.1}
                value={currentTime}
                onChange={seek}
                className="absolute inset-0 w-full opacity-0 cursor-pointer"
                disabled={playerState === "loading" || playerState === "error" || duration === 0}
              />
            </div>
            <span className="text-[11px] text-white/40 tabular-nums w-9 flex-shrink-0">
              {duration > 0 ? fmtSecs(duration) : formatDuration(call.recording_duration_seconds)}
            </span>
          </div>

          {/* Volume */}
          <div className="hidden sm:flex items-center gap-1.5 flex-shrink-0">
            <Volume2 size={13} className="text-white/30" />
            <input
              type="range"
              min={0}
              max={1}
              step={0.05}
              value={volume}
              onChange={changeVolume}
              className="w-16 accent-violet-500 cursor-pointer"
            />
          </div>
        </div>

        {/* Close */}
        <button
          onClick={onClose}
          className="size-7 rounded-md flex items-center justify-center text-white/40 hover:text-white hover:bg-white/[0.06] flex-shrink-0 transition-colors"
          aria-label="Close player"
        >
          <X size={14} />
        </button>
      </div>

      {playerState === "error" && (
        <p className="text-center text-[11px] text-red-600 dark:text-red-400 mt-1">
          {loadError ?? "Unable to load recording. The file may be unavailable."}
        </p>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------------
// Page
// ---------------------------------------------------------------------------

const PAGE_SIZE = 50;

export default function Recordings() {
  const [recordings, setRecordings] = useState<TelephonyCall[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [activeCall, setActiveCall] = useState<TelephonyCall | null>(null);

  const load = useCallback(async (off: number) => {
    setLoading(true);
    setError(null);
    try {
      const res = await listRecordings({ limit: PAGE_SIZE, offset: off });
      setRecordings(res.recordings);
      setTotal(res.total);
      setOffset(off);
    } catch (err) {
      const detail =
        (err as { response?: { data?: { detail?: string } } })?.response?.data
          ?.detail || (err as Error)?.message || "Failed to load recordings";
      setError(detail);
      toast.error(detail);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(0);
  }, [load]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return recordings;
    return recordings.filter(
      (r) =>
        (r.lead_name ?? "").toLowerCase().includes(q) ||
        (r.to_number ?? "").includes(q) ||
        (r.from_number ?? "").includes(q) ||
        (r.status ?? "").includes(q)
    );
  }, [recordings, query]);

  const totalPages = Math.ceil(total / PAGE_SIZE);
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  function playRecording(call: TelephonyCall) {
    setActiveCall(call);
  }

  function stopPlayer() {
    setActiveCall(null);
  }

  return (
    <AppLayout>
      <div className={cn("flex flex-col gap-5 w-full min-w-0", activeCall && "pb-20")}>
        {/* Header */}
        <div className="flex flex-col sm:flex-row sm:items-start sm:justify-between gap-3 shrink-0">
          <div className="min-w-0">
            <h1 className="text-xl sm:text-2xl font-medium text-white">Recordings</h1>
            <p className="text-[13px] text-white/40 mt-1">
              Call recordings stored securely — play audio directly in the browser.
            </p>
          </div>
          <Button
            variant="outline"
            size="sm"
            className="border-white/[0.08] bg-white/[0.03] text-white/80 hover:bg-white/[0.06] hover:text-white self-start"
            onClick={() => load(0)}
            disabled={loading}
          >
            <RefreshCw size={13} className={loading ? "animate-spin" : ""} />
            Refresh
          </Button>
        </div>

        {/* Search + stats bar */}
        <div className="flex flex-col sm:flex-row gap-3 items-start sm:items-center">
          <div className="relative flex-1 max-w-xs">
            <Search
              size={13}
              className="absolute left-3 top-1/2 -translate-y-1/2 text-white/30 pointer-events-none"
            />
            <Input
              placeholder="Search by name or number…"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              className="pl-8 h-8 text-[13px] bg-white/[0.04] border-white/[0.08] text-white placeholder:text-white/25 focus-visible:ring-violet-500/40"
            />
          </div>
          {!loading && (
            <p className="text-[12px] text-white/30">
              {total} recording{total !== 1 ? "s" : ""} total
            </p>
          )}
        </div>

        {/* Table */}
        <div className="rounded-xl border border-white/[0.07] bg-white/[0.02] overflow-hidden">
          {/* Table header */}
          <div className="hidden sm:grid grid-cols-[1fr_140px_100px_100px_80px_48px] gap-4 px-4 py-2.5 border-b border-white/[0.05] bg-white/[0.02]">
            {["Contact", "Date", "Duration", "Status", "Recorded", ""].map((h) => (
              <span key={h} className="text-[11px] font-medium text-white/30 uppercase tracking-wide">
                {h}
              </span>
            ))}
          </div>

          {/* Loading */}
          {loading && (
            <div className="flex items-center justify-center py-16 gap-2 text-white/40">
              <Loader2 size={16} className="animate-spin" />
              <span className="text-[13px]">Loading recordings…</span>
            </div>
          )}

          {/* Error */}
          {!loading && error && (
            <div className="flex flex-col items-center justify-center py-16 gap-2">
              <p className="text-[13px] text-red-600 dark:text-red-400">{error}</p>
              <Button
                variant="outline"
                size="sm"
                className="border-white/[0.08] text-white/60 hover:text-white mt-1"
                onClick={() => load(0)}
              >
                Try again
              </Button>
            </div>
          )}

          {/* Empty */}
          {!loading && !error && filtered.length === 0 && (
            <div className="flex flex-col items-center justify-center py-16 gap-2 text-white/30">
              <Mic size={28} className="mb-1 opacity-40" />
              <p className="text-[13px]">
                {query ? "No recordings match your search." : "No recordings yet."}
              </p>
              {query && (
                <button
                  className="text-[12px] text-violet-600 dark:text-violet-400 hover:underline mt-0.5"
                  onClick={() => setQuery("")}
                >
                  Clear search
                </button>
              )}
            </div>
          )}

          {/* Rows */}
          {!loading && !error && filtered.length > 0 && (
            <div className="divide-y divide-white/[0.04]">
              {filtered.map((rec) => {
                const isActive = activeCall?.id === rec.id;
                const contactName = rec.lead_name || rec.to_number || "Unknown";
                const dateLabel = formatDate(rec.recording_uploaded_at ?? rec.ended_at);
                const timeLabel = formatTime(rec.recording_uploaded_at ?? rec.ended_at);

                return (
                  <div
                    key={rec.id}
                    className={cn(
                      "group flex flex-col sm:grid sm:grid-cols-[1fr_140px_100px_100px_80px_48px] gap-2 sm:gap-4 px-4 py-3.5 transition-colors",
                      isActive
                        ? "bg-violet-500/[0.06] border-l-2 border-l-violet-500"
                        : "hover:bg-white/[0.02]"
                    )}
                  >
                    {/* Contact */}
                    <div className="flex items-center gap-2.5 min-w-0">
                      <div
                        className={cn(
                          "size-7 rounded-full flex items-center justify-center flex-shrink-0 text-[11px] font-semibold",
                          isActive
                            ? "bg-violet-500/20 text-violet-600 dark:text-violet-300"
                            : "bg-white/[0.06] text-white/50"
                        )}
                      >
                        {contactName.charAt(0).toUpperCase()}
                      </div>
                      <div className="min-w-0">
                        <p className="text-[13px] font-medium text-white truncate">
                          {contactName}
                        </p>
                        {rec.lead_name && (
                          <p className="text-[11px] text-white/35 truncate">{rec.to_number}</p>
                        )}
                      </div>
                    </div>

                    {/* Date */}
                    <div className="flex flex-col justify-center">
                      <span className="text-[12px] text-white/70">{dateLabel}</span>
                      <span className="text-[11px] text-white/30">{timeLabel}</span>
                    </div>

                    {/* Duration */}
                    <div className="flex items-center gap-1.5">
                      <Clock size={11} className="text-white/25 flex-shrink-0" />
                      <span className="text-[12px] text-white/60">
                        {formatDuration(rec.recording_duration_seconds ?? rec.duration_seconds)}
                      </span>
                    </div>

                    {/* Status */}
                    <div className="flex items-center">
                      <StatusBadge status={rec.status} />
                    </div>

                    {/* Recorded at indicator */}
                    <div className="hidden sm:flex items-center">
                      <span className="text-[11px] text-white/25">
                        {rec.recording_uploaded_at ? "Uploaded" : "—"}
                      </span>
                    </div>

                    {/* Play button */}
                    <div className="flex items-center justify-end sm:justify-center">
                      <button
                        onClick={() => (isActive ? stopPlayer() : playRecording(rec))}
                        className={cn(
                          "size-7 rounded-full flex items-center justify-center transition-colors flex-shrink-0",
                          isActive
                            ? "bg-violet-500 hover:bg-violet-400"
                            : "bg-white/[0.06] hover:bg-violet-500/80 group-hover:bg-white/[0.1]"
                        )}
                        title={isActive ? "Stop" : "Play recording"}
                      >
                        {isActive ? (
                          <Pause size={12} className="text-white" />
                        ) : (
                          <Play size={12} className="text-white/70 ml-0.5" />
                        )}
                      </button>
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </div>

        {/* Pagination */}
        {!loading && !error && totalPages > 1 && (
          <div className="flex items-center justify-between text-[12px] text-white/40 pb-1">
            <span>
              Page {currentPage} of {totalPages}
            </span>
            <div className="flex gap-2">
              <Button
                variant="outline"
                size="sm"
                disabled={offset === 0}
                onClick={() => load(Math.max(0, offset - PAGE_SIZE))}
                className="h-7 px-3 border-white/[0.08] bg-white/[0.02] text-white/60 hover:text-white text-[12px]"
              >
                Previous
              </Button>
              <Button
                variant="outline"
                size="sm"
                disabled={offset + PAGE_SIZE >= total}
                onClick={() => load(offset + PAGE_SIZE)}
                className="h-7 px-3 border-white/[0.08] bg-white/[0.02] text-white/60 hover:text-white text-[12px]"
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </div>

      {/* Floating audio player */}
      {activeCall && <AudioPlayer call={activeCall} onClose={stopPlayer} />}
    </AppLayout>
  );
}
