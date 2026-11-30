import { useEffect, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { formatCompact, formatDateTime, formatNumber, formatPercent, niceTicks, shortMonth } from './format';
import { TOPIC_COLOR_CYCLE } from './palette';

// The report is laid out on a fixed 16:9 canvas and scaled to fit the window,
// so it always fits on one screen and looks the same on any display.
const CANVAS_WIDTH = 1440;
const CANVAS_HEIGHT = 810;
const CONTROLS_IDLE_MS = 2200;

function fitScale() {
    return Math.min(window.innerWidth / CANVAS_WIDTH, window.innerHeight / CANVAS_HEIGHT);
}

function useFitScale() {
    const [scale, setScale] = useState(fitScale);

    useEffect(() => {
        const handleResize = () => setScale(fitScale());
        window.addEventListener('resize', handleResize);
        return () => window.removeEventListener('resize', handleResize);
    }, []);

    return scale;
}

// true while the pointer has moved recently. Key presses don't count, so the modifier keys of a
// screenshot shortcut never bring the controls back into the shot.
function usePointerActive(idleMs) {
    const [active, setActive] = useState(true);

    useEffect(() => {
        let timer = setTimeout(() => setActive(false), idleMs);
        const wake = () => {
            setActive(true);
            clearTimeout(timer);
            timer = setTimeout(() => setActive(false), idleMs);
        };
        window.addEventListener('pointermove', wake);
        return () => {
            clearTimeout(timer);
            window.removeEventListener('pointermove', wake);
        };
    }, [idleMs]);

    return active;
}

function countOf(list, name) {
    return list.find((item) => item.name === name)?.count || 0;
}

function Panel({ title, meta, aside, children, className = '' }) {
    return (
        <section className={`dash-export-tile flex min-h-0 min-w-0 flex-col p-5 ${className}`}>
            <header className="mb-3 flex items-start justify-between gap-4">
                <div className="min-w-0">
                    <h2 className="text-[16px] font-medium tracking-[-0.01em] text-[var(--ink)]">{title}</h2>
                    {meta && <p className="dash-label mt-0.5 truncate">{meta}</p>}
                </div>
                {aside}
            </header>
            {children}
        </section>
    );
}

function KeyNumber({ label, value, foot }) {
    return (
        <section className="dash-export-tile flex min-h-0 flex-1 flex-col justify-between p-5">
            <p className="dash-label">{label}</p>
            <p className="dash-mono dash-tnum text-[52px] font-medium leading-none tracking-[-0.04em] text-[var(--ink)]">{value}</p>
            <p className="text-[13px] text-[var(--ink-2)]">{foot}</p>
        </section>
    );
}

function Swatch({ className }) {
    return <span className={`inline-block h-2.5 w-2.5 rounded-[3px] ${className}`} aria-hidden="true" />;
}

function MonthChart({ months, selectedMonths, currentMonth }) {
    const ticks = niceTicks(Math.max(...months.map((item) => item.count), 1), 4);
    const top = ticks[ticks.length - 1] || 1;
    const hasSelection = selectedMonths.length > 0;

    return (
        <div className="flex min-h-0 flex-1 flex-col pt-6">
            <div className="flex min-h-0 flex-1">
                <div className="relative w-9 shrink-0" aria-hidden="true">
                    {ticks.map((tick) => (
                        <span
                            key={tick}
                            className="dash-mono dash-tnum absolute right-2.5 translate-y-1/2 text-[11px] text-[var(--ink-3)]"
                            style={{ bottom: `${(tick / top) * 100}%` }}
                        >
                            {formatCompact(tick)}
                        </span>
                    ))}
                </div>

                <div className="relative min-w-0 flex-1">
                    {ticks.map((tick) => (
                        <div
                            key={tick}
                            aria-hidden="true"
                            className={`absolute inset-x-0 h-px ${tick === 0 ? 'bg-[var(--line-strong)]' : 'bg-[var(--line)]'}`}
                            style={{ bottom: `${(tick / top) * 100}%` }}
                        />
                    ))}

                    <div className="absolute inset-0 flex items-end">
                        {months.map((item) => {
                            const isSelected = selectedMonths.includes(item.month);
                            const isPartial = item.month === currentMonth;
                            let fill = 'bg-[var(--bar)]';
                            if (isSelected && isPartial) fill = 'dash-hatch-accent';
                            else if (isSelected) fill = 'bg-[var(--accent)]';
                            else if (isPartial) fill = 'dash-hatch';
                            else if (hasSelection) fill = 'bg-[var(--bar-muted)]';

                            return (
                                <div key={item.month} className="flex h-full min-w-0 flex-1 flex-col items-center justify-end px-2.5">
                                    <span
                                        className={`dash-mono dash-tnum mb-1.5 text-[12px] ${
                                            isSelected || !hasSelection ? 'text-[var(--ink)]' : 'text-[var(--ink-3)]'
                                        }`}
                                    >
                                        {formatNumber(item.count)}
                                    </span>
                                    <span
                                        className={`block w-full max-w-[64px] rounded-t-[3px] ${fill}`}
                                        style={{ height: `${Math.min((item.count / top) * 100, 100)}%`, minHeight: item.count > 0 ? 2 : 0 }}
                                    />
                                </div>
                            );
                        })}
                    </div>
                </div>
            </div>

            <div className="flex pl-9 pt-2">
                {months.map((item, index) => {
                    const isSelected = selectedMonths.includes(item.month);
                    // the year sits under the first column and wherever a new year starts
                    const showYear = index === 0 || item.month.endsWith('-01');
                    return (
                        <div key={item.month} className="min-w-0 flex-1 text-center">
                            <p
                                className={`dash-mono text-[11px] uppercase tracking-wider ${
                                    isSelected ? 'font-semibold text-[var(--ink)]' : 'text-[var(--ink-3)]'
                                }`}
                            >
                                {shortMonth(item.month)}
                                {item.month === currentMonth ? '*' : ''}
                            </p>
                            <p className="dash-mono h-4 text-[10px] text-[var(--ink-3)]">{showYear ? item.month.slice(0, 4) : ''}</p>
                        </div>
                    );
                })}
            </div>
        </div>
    );
}

const PROGRAM_COLUMNS = 'grid grid-cols-[minmax(0,1.25fr)_minmax(0,1fr)_5.5rem_3.5rem] items-center gap-x-4';
const TOPIC_COLUMNS = 'grid grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)_3.5rem] items-center gap-x-4';

function ProgramList({ programs, activeProgram }) {
    const total = programs.reduce((sum, item) => sum + item.count, 0);
    const maxCount = Math.max(...programs.map((item) => item.count), 1);
    const hasActive = activeProgram !== null;

    if (programs.length === 0) {
        return <p className="py-6 text-sm text-[var(--ink-3)]">No check-ins in this view.</p>;
    }

    return (
        <div className="flex min-h-0 flex-1 flex-col">
            <div className={`${PROGRAM_COLUMNS} dash-label border-b border-[var(--line)] pb-2`}>
                <span>Program</span>
                <span>Share</span>
                <span className="text-right">Check-ins</span>
                <span className="text-right">%</span>
            </div>
            <ul className="flex min-h-0 flex-1 flex-col">
                {programs.map((item) => {
                    const isActive = activeProgram === item.name;
                    const barTone = isActive ? 'bg-[var(--accent)]' : hasActive ? 'bg-[var(--bar)]' : 'bg-[var(--dark)]';
                    return (
                        <li key={item.name} className={`${PROGRAM_COLUMNS} max-h-11 min-h-0 flex-1 border-b border-[var(--line)] text-[14px]`}>
                            <span className={`truncate ${isActive ? 'font-medium text-[var(--ink)]' : 'text-[var(--ink)]'}`}>{item.name}</span>
                            <span className="h-1.5 rounded-full bg-[var(--track)]">
                                <span className={`block h-full rounded-full ${barTone}`} style={{ width: `${(item.count / maxCount) * 100}%` }} />
                            </span>
                            <span className="dash-mono dash-tnum text-right text-[13px] text-[var(--ink)]">{formatNumber(item.count)}</span>
                            <span className="dash-mono dash-tnum text-right text-[12px] text-[var(--ink-2)]">{formatPercent(item.count, total, 1)}</span>
                        </li>
                    );
                })}
            </ul>
            <div className={`${PROGRAM_COLUMNS} pt-2.5 text-[14px] font-medium`}>
                <span>All programs</span>
                <span />
                <span className="dash-mono dash-tnum text-right text-[13px]">{formatNumber(total)}</span>
                <span className="dash-mono text-right text-[12px] text-[var(--ink-2)]">100%</span>
            </div>
        </div>
    );
}

function TopicList({ topics, activeTopic }) {
    const maxCount = Math.max(...topics.map((item) => item.count), 1);
    const hasActive = activeTopic !== null;

    if (topics.length === 0) {
        return <p className="py-6 text-sm text-[var(--ink-3)]">No help topics in this view.</p>;
    }

    return (
        <ul className="flex min-h-0 flex-1 flex-col">
            {topics.map((item, index) => {
                const isActive = activeTopic === item.name;
                const color = TOPIC_COLOR_CYCLE[index % TOPIC_COLOR_CYCLE.length];
                const opacity = hasActive && !isActive ? 0.3 : 1;
                return (
                    <li key={item.name} className={`${TOPIC_COLUMNS} max-h-11 min-h-0 flex-1 text-[14px]`}>
                        <span className={`flex min-w-0 items-center gap-2.5 ${isActive ? 'font-medium text-[var(--ink)]' : 'text-[var(--ink-2)]'}`}>
                            <span className="h-2 w-2 shrink-0 rounded-full" style={{ background: color, opacity }} aria-hidden="true" />
                            <span className="truncate">{item.name}</span>
                        </span>
                        <span className="h-2 rounded-full bg-[var(--track)]">
                            <span
                                className="block h-full rounded-full"
                                style={{ width: `${Math.max((item.count / maxCount) * 100, item.count > 0 ? 2 : 0)}%`, background: color, opacity }}
                            />
                        </span>
                        <span className="dash-mono dash-tnum text-right text-[13px] text-[var(--ink)]">{formatNumber(item.count)}</span>
                    </li>
                );
            })}
        </ul>
    );
}

function MetaItem({ label, children }) {
    return (
        <div className="min-w-0">
            <dt className="dash-label">{label}</dt>
            <dd className="mt-1 max-w-[420px] truncate text-[15px] text-[var(--ink)]">{children}</dd>
        </div>
    );
}

// A still, screenshot-ready version of the overview: check-ins, unique students, check-ins by month,
// programs and help topics on one screen, following whatever filters the dashboard has applied.
export default function ExportView({ analytics, periodLabel, sessionLabel, program, helpTopic, selectedMonths, currentMonth, onClose }) {
    const scale = useFitScale();
    const controlsActive = usePointerActive(CONTROLS_IDLE_MS);
    const dialogRef = useRef(null);
    const closeRef = useRef(onClose);
    const [generatedAt] = useState(() => new Date());
    const [returnFocusTo] = useState(() => document.activeElement);

    useEffect(() => {
        closeRef.current = onClose;
    }, [onClose]);

    useEffect(() => {
        const handleKeyDown = (event) => {
            if (event.key === 'Escape') closeRef.current();
        };
        const rootStyle = document.documentElement.style;
        const previousOverflow = rootStyle.overflow;
        rootStyle.overflow = 'hidden';
        window.addEventListener('keydown', handleKeyDown);
        dialogRef.current?.focus();
        return () => {
            window.removeEventListener('keydown', handleKeyDown);
            rootStyle.overflow = previousOverflow;
            returnFocusTo?.focus?.();
        };
    }, [returnFocusTo]);

    const summary = analytics.summary;
    const months = analytics.attendance_by_month || [];
    const frequency = analytics.attendance_frequency || [];
    const returningStudents = countOf(frequency, '2-5 times') + countOf(frequency, 'More than 5 times');
    const averageVisits = summary.total_students > 0 ? summary.total_checkins / summary.total_students : 0;
    const hasPartial = months.some((item) => item.month === currentMonth);
    const programs = analytics.attendance_by_program || [];

    return createPortal(
        <div
            ref={dialogRef}
            className="dash dash-export"
            role="dialog"
            aria-modal="true"
            aria-label="Dashboard export, ready for a screenshot"
            tabIndex={-1}
        >
            <div className="dash-export-stage">
                <div className="dash-export-canvas flex flex-col px-10 pb-8 pt-7" style={{ transform: `scale(${scale})` }}>
                    <header className="mb-5 flex items-end justify-between gap-10 border-b border-[var(--line-strong)] pb-5">
                        <div className="flex shrink-0 items-center gap-3.5">
                            <img src="/studyClub.svg" alt="" width="40" height="40" className="h-10 w-10 rounded-[9px]" />
                            <div>
                                <p className="text-[22px] font-semibold leading-tight tracking-[-0.035em]">Study Club</p>
                                <p className="dash-label mt-0.5">Check-in report</p>
                            </div>
                        </div>
                        <dl className="flex min-w-0 items-end gap-10">
                            <MetaItem label="Period">{periodLabel}</MetaItem>
                            <MetaItem label="Session">{sessionLabel}</MetaItem>
                            {program && <MetaItem label="Program">{program}</MetaItem>}
                            {helpTopic && <MetaItem label="Help topic">{helpTopic}</MetaItem>}
                            <MetaItem label="Generated">
                                <span className="dash-mono text-[14px]">{formatDateTime(generatedAt.toISOString())}</span>
                            </MetaItem>
                        </dl>
                    </header>

                    <div className="grid min-h-0 flex-1 grid-cols-[300px_minmax(0,1fr)] grid-rows-[minmax(0,0.82fr)_minmax(0,1fr)] gap-4">
                        <div className="flex min-h-0 flex-col gap-4">
                            <KeyNumber
                                label="Check-ins"
                                value={formatNumber(summary.total_checkins)}
                                foot={
                                    <>
                                        <span className="dash-mono text-[var(--ink)]">{averageVisits.toFixed(1)}</span> visits per student
                                    </>
                                }
                            />
                            <KeyNumber
                                label="Unique students"
                                value={formatNumber(summary.total_students)}
                                foot={
                                    <>
                                        <span className="dash-mono text-[var(--ink)]">{formatPercent(returningStudents, summary.total_students)}</span> came back
                                        for 2+ sessions
                                    </>
                                }
                            />
                        </div>

                        <Panel
                            title="Check-ins by month"
                            meta={`All check-ins · last ${months.length} months`}
                            aside={
                                <div className="dash-label flex shrink-0 items-center gap-3">
                                    <span className="flex items-center gap-1.5">
                                        <Swatch className="bg-[var(--bar)]" /> Check-ins
                                    </span>
                                    {selectedMonths.length > 0 && (
                                        <span className="flex items-center gap-1.5">
                                            <Swatch className="bg-[var(--accent)]" /> In period
                                        </span>
                                    )}
                                    {hasPartial && (
                                        <span className="flex items-center gap-1.5">
                                            <Swatch className="dash-hatch" /> * Month to date
                                        </span>
                                    )}
                                </div>
                            }
                        >
                            {months.length === 0 ? (
                                <p className="py-16 text-center text-sm text-[var(--ink-3)]">No check-ins recorded yet.</p>
                            ) : (
                                <MonthChart months={months} selectedMonths={selectedMonths} currentMonth={currentMonth} />
                            )}
                        </Panel>

                        <div className="col-span-2 grid min-h-0 grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)] gap-4">
                            <Panel title="Programs" meta={`${programs.length} programs · share of check-ins`}>
                                <ProgramList programs={programs} activeProgram={program} />
                            </Panel>
                            <Panel title="Help topics" meta="Picked at check-in · one check-in can name several">
                                <TopicList topics={analytics.help_topics || []} activeTopic={helpTopic} />
                            </Panel>
                        </div>
                    </div>
                </div>
            </div>

            <div className={`dash-export-controls ${controlsActive ? '' : 'is-idle'}`}>
                <span className="dash-label whitespace-nowrap">Ready for a screenshot · Esc to close</span>
                <button type="button" onClick={onClose} className="dash-btn px-3 py-1.5 text-sm">
                    Close
                </button>
            </div>
        </div>,
        document.body,
    );
}
