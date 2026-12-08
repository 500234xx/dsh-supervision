// 青衡纯中文日期、月份与 ISO 周次选择控件（彻底取代原生英文 date/month 输入框）
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import * as QinghengUi from '@dsh-web/ui';
import { Button, Icon, IconButton, useToast } from '@dsh-web/ui';
import { todayIsoCn } from '../lib/status.js';

const WEEKDAYS_CN = ['一', '二', '三', '四', '五', '六', '日'];
const DAY_MS = 86400000;

function getPortalTarget() {
    if (typeof document === 'undefined') return null;
    return document.getElementById('q-portal-host') || document.body;
}

function useFloatingRect(open, wrapRef, estHeight = 290) {
    const [rect, setRect] = useState(null);
    useEffect(() => {
        if (!open || typeof window === 'undefined') return undefined;
        const sync = () => {
            const el = wrapRef.current;
            if (!el) return;
            const r = el.getBoundingClientRect();
            const vh = window.innerHeight || 800;
            const vw = window.innerWidth || 1280;
            const spaceBelow = vh - r.bottom;
            const openUp = spaceBelow < estHeight && r.top > spaceBelow;
            setRect({
                top: r.top,
                bottom: r.bottom,
                left: r.left,
                width: r.width,
                vh,
                vw,
                openUp,
            });
        };
        sync();
        window.addEventListener('scroll', sync, true);
        window.addEventListener('resize', sync);
        return () => {
            window.removeEventListener('scroll', sync, true);
            window.removeEventListener('resize', sync);
        };
    }, [open, wrapRef, estHeight]);
    return rect;
}

function useDismissPopover(open, setOpen, wrapRef, popRef) {
    useEffect(() => {
        if (!open || typeof document === 'undefined') return undefined;
        const onDown = (e) => {
            const inWrap = wrapRef.current && wrapRef.current.contains(e.target);
            const inPop = popRef.current && popRef.current.contains(e.target);
            if (!inWrap && !inPop) setOpen(false);
        };
        const onKey = (e) => {
            if (e.key === 'Escape') {
                e.preventDefault();
                e.stopPropagation();
                e.stopImmediatePropagation?.();
                setOpen(false);
            }
        };
        document.addEventListener('mousedown', onDown);
        document.addEventListener('keydown', onKey, true);
        return () => {
            document.removeEventListener('mousedown', onDown);
            document.removeEventListener('keydown', onKey, true);
        };
    }, [open, setOpen, wrapRef, popRef]);
}

export function parseIsoDateParts(isoStr) {
    const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(isoStr || '').trim());
    if (!m) return null;
    const y = Number(m[1]);
    const mo = Number(m[2]);
    const d = Number(m[3]);
    if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
    const dt = new Date(Date.UTC(y, mo - 1, d));
    if (dt.getUTCFullYear() !== y || dt.getUTCMonth() !== mo - 1 || dt.getUTCDate() !== d) {
        return null;
    }
    return { y, m: mo, d };
}

export function normalizeTypedCnDate(raw) {
    const trimmed = String(raw ?? '').trim();
    if (!trimmed) return '';
    if (parseIsoDateParts(trimmed)) return trimmed;
    const flex =
        /^(\d{4})[-/.](\d{1,2})[-/.](\d{1,2})$/.exec(trimmed) ||
        /^(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日?$/.exec(trimmed);
    if (!flex) return null;
    const normalized = `${flex[1]}-${String(Number(flex[2])).padStart(2, '0')}-${String(Number(flex[3])).padStart(2, '0')}`;
    return parseIsoDateParts(normalized) ? normalized : null;
}

export function isoDateToIsoWeek(isoStr = todayIsoCn()) {
    const parts = parseIsoDateParts(isoStr) || parseIsoDateParts(todayIsoCn()) || { y: 2026, m: 11, d: 30 };
    const utcMs = Date.UTC(parts.y, parts.m - 1, parts.d);
    const dow = (new Date(utcMs).getUTCDay() + 6) % 7; // 周一 = 0 .. 周日 = 6
    const monMs = utcMs - dow * DAY_MS;
    const thuMs = monMs + 3 * DAY_MS;
    const isoYear = new Date(thuMs).getUTCFullYear();
    const jan4Ms = Date.UTC(isoYear, 0, 4);
    const jan4Dow = (new Date(jan4Ms).getUTCDay() + 6) % 7;
    const week1MonMs = jan4Ms - jan4Dow * DAY_MS;
    const weekNo = 1 + Math.round((monMs - week1MonMs) / (7 * DAY_MS));
    return `${isoYear}-W${String(weekNo).padStart(2, '0')}`;
}

export function currentIsoWeekCn() {
    return isoDateToIsoWeek(todayIsoCn());
}

export function parseIsoWeekRange(weekKey) {
    const m = /^(\d{4})-W(\d{1,2})$/i.exec(String(weekKey || '').trim());
    if (!m) return null;
    const isoYear = Number(m[1]);
    const weekNo = Number(m[2]);
    if (weekNo < 1 || weekNo > 53) return null;
    const jan4Ms = Date.UTC(isoYear, 0, 4);
    const jan4Dow = (new Date(jan4Ms).getUTCDay() + 6) % 7;
    const week1MonMs = jan4Ms - jan4Dow * DAY_MS;
    const monMs = week1MonMs + (weekNo - 1) * 7 * DAY_MS;
    const sunMs = monMs + 6 * DAY_MS;
    const mon = new Date(monMs);
    const sun = new Date(sunMs);
    const pad2 = (n) => String(n).padStart(2, '0');
    return {
        isoYear,
        weekNo,
        monM: mon.getUTCMonth() + 1,
        monD: mon.getUTCDate(),
        sunM: sun.getUTCMonth() + 1,
        sunD: sun.getUTCDate(),
        startIso: `${mon.getUTCFullYear()}-${pad2(mon.getUTCMonth() + 1)}-${pad2(mon.getUTCDate())}`,
        endIso: `${sun.getUTCFullYear()}-${pad2(sun.getUTCMonth() + 1)}-${pad2(sun.getUTCDate())}`,
    };
}

export function stepIsoWeek(weekKey, deltaWeeks) {
    const r = parseIsoWeekRange(weekKey) || parseIsoWeekRange(currentIsoWeekCn());
    if (!r) return currentIsoWeekCn();
    const parts = parseIsoDateParts(r.startIso);
    const shifted = new Date(Date.UTC(parts.y, parts.m - 1, parts.d) + deltaWeeks * 7 * DAY_MS);
    const pad2 = (n) => String(n).padStart(2, '0');
    return isoDateToIsoWeek(
        `${shifted.getUTCFullYear()}-${pad2(shifted.getUTCMonth() + 1)}-${pad2(shifted.getUTCDate())}`,
    );
}

export function formatIsoWeekCompact(weekKey) {
    const r = parseIsoWeekRange(weekKey);
    if (!r) return String(weekKey || '');
    const pad2 = (n) => String(n).padStart(2, '0');
    return `${r.isoYear}年第${r.weekNo}周（${pad2(r.monM)}.${pad2(r.monD)}—${pad2(r.sunM)}.${pad2(r.sunD)}）`;
}

export function formatOfficialPeriodSubtitle(periodType, periodKey) {
    if (periodType === 'weekly' || String(periodKey || '').includes('-W')) {
        const r = parseIsoWeekRange(periodKey);
        if (!r) return `（${periodKey || ''}）`;
        return `（${r.isoYear}年第${r.weekNo}周 · ${r.monM}月${r.monD}日—${r.sunM}月${r.sunD}日）`;
    }
    const m = /^(\d{4})-(\d{2})$/.exec(String(periodKey || '').trim());
    if (m) {
        return `（${Number(m[1])}年${Number(m[2])}月）`;
    }
    return `（${periodKey || ''}）`;
}

export function stepYearMonth(ymStr, deltaMonths) {
    const m = /^(\d{4})-(\d{2})$/.exec(String(ymStr || '').trim());
    const baseY = m ? Number(m[1]) : Number(todayIsoCn().slice(0, 4));
    const baseM = m ? Number(m[2]) : Number(todayIsoCn().slice(5, 7));
    const total = baseY * 12 + (baseM - 1) + deltaMonths;
    const ny = Math.floor(total / 12);
    const nm = (total % 12) + 1;
    return `${ny}-${String(nm).padStart(2, '0')}`;
}

export function DatePickerCn({
    value = '',
    onChange,
    placeholder = 'YYYY-MM-DD',
    allowClear = true,
    disabled = false,
    invalid = false,
    size = 'md',
    className = '',
    testId,
    'data-testid': dataTestId,
}) {
    const today = todayIsoCn();
    const toast = useToast();
    const [open, setOpen] = useState(false);
    const [draft, setDraft] = useState(value || '');
    const [inputError, setInputError] = useState('');
    const wrapRef = useRef(null);
    const popRef = useRef(null);
    const anchorRect = useFloatingRect(open, wrapRef, 300);

    useDismissPopover(open, setOpen, wrapRef, popRef);

    useEffect(() => {
        setDraft(value || '');
        setInputError('');
    }, [value]);

    const initParts = parseIsoDateParts(value) || parseIsoDateParts(today) || { y: 2026, m: 11, d: 1 };
    const [viewY, setViewY] = useState(initParts.y);
    const [viewM, setViewM] = useState(initParts.m);

    useEffect(() => {
        if (open) {
            const p = parseIsoDateParts(value) || parseIsoDateParts(today);
            if (p) {
                setViewY(p.y);
                setViewM(p.m);
            }
        }
    }, [open, value, today]);

    const stepMonth = (delta) => {
        const nextYm = stepYearMonth(`${viewY}-${String(viewM).padStart(2, '0')}`, delta);
        const [ny, nm] = nextYm.split('-').map(Number);
        setViewY(ny);
        setViewM(nm);
    };

    const daysGrid = useMemo(() => {
        const firstDow = (new Date(Date.UTC(viewY, viewM - 1, 1)).getUTCDay() + 6) % 7;
        const daysInCur = new Date(Date.UTC(viewY, viewM, 0)).getUTCDate();
        const prevDays = new Date(Date.UTC(viewY, viewM - 1, 0)).getUTCDate();
        const prevYm = stepYearMonth(`${viewY}-${String(viewM).padStart(2, '0')}`, -1);
        const nextYm = stepYearMonth(`${viewY}-${String(viewM).padStart(2, '0')}`, 1);
        const pad2 = (n) => String(n).padStart(2, '0');
        const curYm = `${viewY}-${pad2(viewM)}`;

        const cells = [];
        for (let i = firstDow - 1; i >= 0; i -= 1) {
            const d = prevDays - i;
            cells.push({ iso: `${prevYm}-${pad2(d)}`, day: d, muted: true });
        }
        for (let d = 1; d <= daysInCur; d += 1) {
            cells.push({ iso: `${curYm}-${pad2(d)}`, day: d, muted: false });
        }
        const rem = (7 - (cells.length % 7)) % 7;
        for (let d = 1; d <= rem; d += 1) {
            cells.push({ iso: `${nextYm}-${pad2(d)}`, day: d, muted: true });
        }
        return cells;
    }, [viewY, viewM]);

    const commitIso = (nextVal) => {
        setDraft(nextVal);
        setInputError('');
        onChange?.(nextVal);
    };

    const handleInputChange = (e) => {
        const raw = e.target.value;
        setDraft(raw);
        if (inputError) setInputError('');
        const normalized = normalizeTypedCnDate(raw);
        if (normalized === '') {
            onChange?.('');
        } else if (normalized) {
            onChange?.(normalized);
        }
    };

    const handleBlur = () => {
        const trimmed = draft.trim();
        if (!trimmed) {
            setDraft('');
            setInputError('');
            if (value) onChange?.('');
            return;
        }
        // 支持用户输入 2026-11-5 或 2026年12月31日 自动归一化为标准 ISO 日期；非法输入显式报错提示，不静默擦除
        const normalized = normalizeTypedCnDate(trimmed);
        if (normalized) {
            commitIso(normalized);
            return;
        }
        const msg = '请输入有效日期（如 2026-12-31 或 2026年12月31日）';
        setInputError(msg);
        toast?.(msg, 'danger');
    };

    const effTestId = testId || dataTestId;
    const portalTarget = getPortalTarget();
    const hasInvalid = invalid || Boolean(inputError);
    const TextInput = QinghengUi['Input'] || 'input';

    return (
        <div ref={wrapRef} className={`sup-date-picker ${className}`.trim()}>
            <div className="sup-date-picker__box">
                <TextInput
                    type="text"
                    inputMode="text"
                    disabled={disabled}
                    {...(QinghengUi['Input']
                        ? { invalid: hasInvalid, size }
                        : { 'aria-invalid': hasInvalid ? 'true' : undefined })}
                    className="sup-date-picker__input"
                    value={draft}
                    placeholder={placeholder}
                    onFocus={() => !disabled && setOpen(true)}
                    onChange={handleInputChange}
                    onBlur={handleBlur}
                    data-testid={effTestId}
                />
                {allowClear && (value || draft) && !disabled ? (
                    <IconButton
                        size="sm"
                        icon="x"
                        label="清空日期"
                        className="sup-date-picker__clear"
                        onClick={(e) => {
                            e.stopPropagation();
                            commitIso('');
                        }}
                    />
                ) : null}
                <IconButton
                    size="sm"
                    icon="calendar"
                    label="展开中文日历"
                    disabled={disabled}
                    className="sup-date-picker__btn"
                    onClick={() => !disabled && setOpen((p) => !p)}
                />
            </div>
            {inputError ? (
                <div className="sup-date-picker__error" role="alert">
                    {inputError}
                </div>
            ) : null}

            {open && anchorRect && portalTarget
                ? createPortal(
                      <div
                          ref={popRef}
                          className="q-pop sup-cn-cal-pop"
                          role="dialog"
                          aria-label="中文日期选择"
                          style={{
                              position: 'fixed',
                              left: Math.max(8, Math.min(anchorRect.left, anchorRect.vw - 276)),
                              width: 268,
                              maxHeight: 'none',
                              ...(anchorRect.openUp
                                  ? { bottom: anchorRect.vh - anchorRect.top + 4 }
                                  : { top: anchorRect.bottom + 4 }),
                          }}
                      >
                          <div className="sup-cn-cal__head">
                              <IconButton
                                  icon="chevronLeft"
                                  size="sm"
                                  label="上一月"
                                  onClick={() => stepMonth(-1)}
                              />
                              <span className="sup-cn-cal__title">{`${viewY}年${viewM}月`}</span>
                              <IconButton
                                  icon="chevronRight"
                                  size="sm"
                                  label="下一月"
                                  onClick={() => stepMonth(1)}
                              />
                          </div>

                          <div className="sup-cn-cal__weekdays">
                              {WEEKDAYS_CN.map((w) => (
                                  <span key={w}>{w}</span>
                              ))}
                          </div>

                          <div className="sup-cn-cal__days">
                              {daysGrid.map((c) => {
                                  const isSelected = value === c.iso;
                                  const isToday = today === c.iso;
                                  return (
                                      <button
                                          key={c.iso}
                                          type="button"
                                          className="sup-cn-cal__day"
                                          data-selected={isSelected ? 'true' : undefined}
                                          data-today={isToday ? 'true' : undefined}
                                          data-muted={c.muted ? 'true' : undefined}
                                          onClick={() => {
                                              commitIso(c.iso);
                                              setOpen(false);
                                          }}
                                      >
                                          {c.day}
                                      </button>
                                  );
                              })}
                          </div>

                          <div className="sup-cn-cal__foot">
                              {allowClear ? (
                                  <Button
                                      size="sm"
                                      variant="ghost"
                                      onClick={() => {
                                          commitIso('');
                                          setOpen(false);
                                      }}
                                  >
                                      清空
                                  </Button>
                              ) : (
                                  <span />
                              )}
                              <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() => {
                                      commitIso(today);
                                      setOpen(false);
                                  }}
                              >
                                  今天
                              </Button>
                          </div>
                      </div>,
                      portalTarget,
                  )
                : null}
        </div>
    );
}

export const DateInputCn = DatePickerCn;

export function MonthPickerCn({
    value = '',
    onChange,
    disabled = false,
    className = '',
    testId,
    'data-testid': dataTestId,
}) {
    const curYm = todayIsoCn().slice(0, 7);
    const effYm = /^\d{4}-\d{2}$/.test(value) ? value : curYm;
    const [curY, curM] = effYm.split('-').map(Number);

    const [open, setOpen] = useState(false);
    const [panelYear, setPanelYear] = useState(curY);
    const wrapRef = useRef(null);
    const popRef = useRef(null);
    const anchorRect = useFloatingRect(open, wrapRef, 240);

    useDismissPopover(open, setOpen, wrapRef, popRef);

    useEffect(() => {
        if (open) setPanelYear(curY);
    }, [open, curY]);

    const effTestId = testId || dataTestId;
    const portalTarget = getPortalTarget();

    return (
        <div ref={wrapRef} className={`sup-period-stepper ${className}`.trim()} data-testid={effTestId}>
            <IconButton
                icon="chevronLeft"
                size="sm"
                label="上一月"
                disabled={disabled}
                onClick={() => onChange?.(stepYearMonth(effYm, -1))}
            />
            <Button
                size="sm"
                variant="ghost"
                icon="calendar"
                disabled={disabled}
                className="sup-period-stepper__trigger"
                data-open={open ? 'true' : undefined}
                onClick={() => !disabled && setOpen((p) => !p)}
            >
                {`${curY}年${curM}月`}
            </Button>
            <IconButton
                icon="chevronRight"
                size="sm"
                label="下一月"
                disabled={disabled}
                onClick={() => onChange?.(stepYearMonth(effYm, 1))}
            />

            {open && anchorRect && portalTarget
                ? createPortal(
                      <div
                          ref={popRef}
                          className="q-pop sup-cn-cal-pop"
                          role="dialog"
                          aria-label="中文月份选择"
                          style={{
                              position: 'fixed',
                              left: Math.max(8, Math.min(anchorRect.left, anchorRect.vw - 252)),
                              width: 240,
                              maxHeight: 'none',
                              ...(anchorRect.openUp
                                  ? { bottom: anchorRect.vh - anchorRect.top + 4 }
                                  : { top: anchorRect.bottom + 4 }),
                          }}
                      >
                          <div className="sup-cn-cal__head">
                              <IconButton
                                  icon="chevronLeft"
                                  size="sm"
                                  label="上一年"
                                  onClick={() => setPanelYear((y) => y - 1)}
                              />
                              <span className="sup-cn-cal__title">{`${panelYear}年`}</span>
                              <IconButton
                                  icon="chevronRight"
                                  size="sm"
                                  label="下一年"
                                  onClick={() => setPanelYear((y) => y + 1)}
                              />
                          </div>
                          <div className="sup-cn-cal__months">
                              {Array.from({ length: 12 }, (_, idx) => {
                                  const mNum = idx + 1;
                                  const ym = `${panelYear}-${String(mNum).padStart(2, '0')}`;
                                  const sel = ym === effYm;
                                  return (
                                      <button
                                          key={ym}
                                          type="button"
                                          className="sup-cn-cal__month"
                                          data-selected={sel ? 'true' : undefined}
                                          onClick={() => {
                                              onChange?.(ym);
                                              setOpen(false);
                                          }}
                                      >
                                          {`${mNum}月`}
                                      </button>
                                  );
                              })}
                          </div>
                          <div className="sup-cn-cal__foot" style={{ justifyContent: 'flex-end' }}>
                              <Button
                                  size="sm"
                                  variant="secondary"
                                  onClick={() => {
                                      onChange?.(curYm);
                                      setOpen(false);
                                  }}
                              >
                                  本月
                              </Button>
                          </div>
                      </div>,
                      portalTarget,
                  )
                : null}
        </div>
    );
}

export function WeekPickerCn({
    value = '',
    onChange,
    disabled = false,
    className = '',
    testId,
    'data-testid': dataTestId,
}) {
    const thisWeek = currentIsoWeekCn();
    const effWeek = parseIsoWeekRange(value) ? value : thisWeek;
    const [open, setOpen] = useState(false);
    const wrapRef = useRef(null);
    const popRef = useRef(null);
    const anchorRect = useFloatingRect(open, wrapRef, 280);

    useDismissPopover(open, setOpen, wrapRef, popRef);

    const nearbyWeeks = useMemo(() => {
        const list = [];
        for (let offset = -6; offset <= 4; offset += 1) {
            const wk = stepIsoWeek(effWeek, offset);
            list.push({ value: wk, label: formatIsoWeekCompact(wk) });
        }
        return list;
    }, [effWeek]);

    const effTestId = testId || dataTestId;
    const portalTarget = getPortalTarget();

    return (
        <div style={{ display: 'inline-flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
            <div ref={wrapRef} className={`sup-period-stepper ${className}`.trim()} data-testid={effTestId}>
                <IconButton
                    icon="chevronLeft"
                    size="sm"
                    label="上一周"
                    disabled={disabled}
                    onClick={() => onChange?.(stepIsoWeek(effWeek, -1))}
                />
                <Button
                    size="sm"
                    variant="ghost"
                    icon="calendar"
                    disabled={disabled}
                    className="sup-period-stepper__trigger"
                    data-open={open ? 'true' : undefined}
                    onClick={() => !disabled && setOpen((p) => !p)}
                >
                    {formatIsoWeekCompact(effWeek)}
                </Button>
                <IconButton
                    icon="chevronRight"
                    size="sm"
                    label="下一周"
                    disabled={disabled}
                    onClick={() => onChange?.(stepIsoWeek(effWeek, 1))}
                />
            </div>

            {effWeek !== thisWeek ? (
                <Button size="sm" variant="secondary" disabled={disabled} onClick={() => onChange?.(thisWeek)}>
                    本周
                </Button>
            ) : (
                <Button size="sm" variant="ghost" disabled onClick={() => onChange?.(thisWeek)}>
                    本周
                </Button>
            )}

            {open && anchorRect && portalTarget
                ? createPortal(
                      <div
                          ref={popRef}
                          className="q-pop"
                          role="listbox"
                          aria-label="选择汇报周次"
                          style={{
                              position: 'fixed',
                              left: Math.max(8, Math.min(anchorRect.left, anchorRect.vw - 280)),
                              minWidth: 268,
                              ...(anchorRect.openUp
                                  ? { bottom: anchorRect.vh - anchorRect.top + 4 }
                                  : { top: anchorRect.bottom + 4 }),
                          }}
                      >
                          {nearbyWeeks.map((wk) => (
                              <button
                                  key={wk.value}
                                  type="button"
                                  role="option"
                                  aria-selected={wk.value === effWeek ? 'true' : 'false'}
                                  className="q-combo__option"
                                  onClick={() => {
                                      onChange?.(wk.value);
                                      setOpen(false);
                                  }}
                              >
                                  <span>{wk.label}</span>
                                  {wk.value === thisWeek ? (
                                      <span className="q-combo__option-sub">本周</span>
                                  ) : null}
                              </button>
                          ))}
                      </div>,
                      portalTarget,
                  )
                : null}
        </div>
    );
}
