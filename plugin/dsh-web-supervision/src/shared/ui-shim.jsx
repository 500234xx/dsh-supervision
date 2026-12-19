// 督办场景 @dsh-web/ui 共享复合扩展层：保留全部青衡基础组件，统一提供必填红星 Field 及无原生控件的 CheckControl / SuggestInput / NumberStepper / CollapseBox。
import React, { useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import { HelpTip, Icon, IconButton, Input } from '@dsh-web/ui-base';

export * from '@dsh-web/ui-base';

function resolvePortalHost() {
    if (typeof document === 'undefined') return null;
    return document.getElementById('q-portal-host') || document.body;
}

export function Field({
    label,
    helpTip,
    hint,
    error,
    required = false,
    className = '',
    children,
}) {
    return (
        <div className={`q-field sup-field ${className}`.trim()}>
            {label ? (
                <label className="q-field__label">
                    <span>
                        {label}
                        {required ? (
                            <span className="sup-field-req" aria-hidden="true">
                                {' '}
                                *
                            </span>
                        ) : null}
                    </span>
                    {helpTip ? <HelpTip text={helpTip} /> : null}
                </label>
            ) : null}
            {children}
            {error ? (
                <div className="q-field__error">{error}</div>
            ) : hint ? (
                <div className="q-field__hint">{hint}</div>
            ) : null}
        </div>
    );
}

export function CheckControl({
    checked = false,
    indeterminate = false,
    onChange,
    disabled = false,
    label,
    title,
    children,
    className = '',
    testId,
    'data-testid': dataTestId,
}) {
    const effTestId = testId || dataTestId;
    const ariaChecked = indeterminate ? 'mixed' : checked ? 'true' : 'false';
    return (
        <button
            type="button"
            role="checkbox"
            aria-checked={ariaChecked}
            aria-label={label}
            title={title}
            disabled={disabled}
            data-testid={effTestId}
            data-checked={checked ? 'true' : undefined}
            data-indeterminate={indeterminate ? 'true' : undefined}
            className={`sup-check-ctrl ${className}`.trim()}
            onClick={(e) => {
                e.stopPropagation();
                if (!disabled) {
                    onChange?.(!checked);
                }
            }}
        >
            <span className="sup-check-ctrl__box" aria-hidden="true">
                {indeterminate ? (
                    <Icon name="minus" size={11} />
                ) : checked ? (
                    <Icon name="check" size={11} />
                ) : null}
            </span>
            {children ? <span className="sup-check-ctrl__label">{children}</span> : null}
        </button>
    );
}

export function SuggestInput({
    value = '',
    onChange,
    options = [],
    placeholder = '选择或输入…',
    disabled = false,
    invalid = false,
    size = 'md',
    allowClear = false,
    className = '',
    testId,
    'data-testid': dataTestId,
}) {
    const effTestId = testId || dataTestId;
    const [open, setOpen] = useState(false);
    const [showAll, setShowAll] = useState(false);
    const [activeIdx, setActiveIdx] = useState(-1);
    const [anchorRect, setAnchorRect] = useState(null);
    const wrapRef = useRef(null);
    const popRef = useRef(null);
    const composingRef = useRef(false);

    const normalizedOptions = useMemo(() => {
        const seen = new Set();
        const out = [];
        for (const item of options || []) {
            if (item == null) continue;
            const val = typeof item === 'object' ? String(item.value ?? item.label ?? '').trim() : String(item).trim();
            if (!val || seen.has(val)) continue;
            seen.add(val);
            const lbl = typeof item === 'object' ? String(item.label ?? val).trim() : val;
            const sub = typeof item === 'object' && item.sub ? String(item.sub).trim() : '';
            out.push({ value: val, label: lbl, sub });
        }
        return out;
    }, [options]);

    const strVal = String(value ?? '');

    const filteredOptions = useMemo(() => {
        if (showAll) return normalizedOptions;
        const q = strVal.trim().toLowerCase();
        if (!q) return normalizedOptions;
        const matched = normalizedOptions.filter(
            (o) =>
                o.label.toLowerCase().includes(q) ||
                o.value.toLowerCase().includes(q) ||
                (o.sub && o.sub.toLowerCase().includes(q)),
        );
        return matched;
    }, [normalizedOptions, strVal, showAll]);

    useEffect(() => {
        if (!open || typeof window === 'undefined') return undefined;
        const sync = () => {
            const el = wrapRef.current;
            if (!el) return;
            const r = el.getBoundingClientRect();
            const vh = window.innerHeight || 800;
            const vw = window.innerWidth || 1280;
            const spaceBelow = vh - r.bottom;
            const openUp = spaceBelow < 240 && r.top > spaceBelow;
            setAnchorRect({
                top: r.top,
                bottom: r.bottom,
                left: r.left,
                width: Math.max(r.width, 180),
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
    }, [open, filteredOptions.length]);

    useEffect(() => {
        if (!open || typeof document === 'undefined') return undefined;
        const onDown = (ev) => {
            const inWrap = wrapRef.current && wrapRef.current.contains(ev.target);
            const inPop = popRef.current && popRef.current.contains(ev.target);
            if (!inWrap && !inPop) {
                setOpen(false);
                setShowAll(false);
                setActiveIdx(-1);
            }
        };
        const onKey = (ev) => {
            if (ev.key === 'Escape') {
                ev.preventDefault();
                ev.stopPropagation();
                ev.stopImmediatePropagation?.();
                setOpen(false);
                setShowAll(false);
                setActiveIdx(-1);
            }
        };
        document.addEventListener('mousedown', onDown);
        document.addEventListener('keydown', onKey, true);
        return () => {
            document.removeEventListener('mousedown', onDown);
            document.removeEventListener('keydown', onKey, true);
        };
    }, [open]);

    const commitOption = (optVal) => {
        onChange?.(optVal);
        setOpen(false);
        setShowAll(false);
        setActiveIdx(-1);
    };

    const handleKeyDown = (e) => {
        if (composingRef.current || e.nativeEvent?.isComposing) return;
        if (e.key === 'Escape' && open) {
            e.preventDefault();
            e.stopPropagation();
            setOpen(false);
            setShowAll(false);
            setActiveIdx(-1);
            return;
        }
        if (e.key === 'ArrowDown') {
            if (!open && normalizedOptions.length > 0) {
                e.preventDefault();
                setShowAll(true);
                setOpen(true);
                setActiveIdx(0);
                return;
            }
            if (open && filteredOptions.length > 0) {
                e.preventDefault();
                setActiveIdx((i) => (i + 1) % filteredOptions.length);
            }
            return;
        }
        if (e.key === 'ArrowUp' && open && filteredOptions.length > 0) {
            e.preventDefault();
            setActiveIdx((i) => (i <= 0 ? filteredOptions.length - 1 : i - 1));
            return;
        }
        if (e.key === 'Enter' && open && activeIdx >= 0 && activeIdx < filteredOptions.length) {
            e.preventDefault();
            commitOption(filteredOptions[activeIdx].value);
        }
    };

    const portalTarget = resolvePortalHost();
    const showDropdown = open && !disabled && filteredOptions.length > 0 && anchorRect && portalTarget;
    const hasTools = Boolean((allowClear && strVal && !disabled) || (normalizedOptions.length > 0 && !disabled));

    return (
        <div
            ref={wrapRef}
            className={`sup-suggest ${hasTools ? 'sup-suggest--with-tools' : ''} ${className}`.trim()}
        >
            <Input
                size={size}
                invalid={invalid}
                disabled={disabled}
                value={strVal}
                placeholder={placeholder}
                className="sup-suggest__input"
                autoComplete="off"
                data-testid={effTestId}
                onCompositionStart={() => {
                    composingRef.current = true;
                }}
                onCompositionEnd={() => {
                    composingRef.current = false;
                }}
                onFocus={() => {
                    if (!disabled && normalizedOptions.length > 0) {
                        setShowAll(true);
                        setOpen(true);
                    }
                }}
                onChange={(e) => {
                    const next = e.target.value;
                    setShowAll(false);
                    setActiveIdx(-1);
                    if (!disabled && normalizedOptions.length > 0) {
                        setOpen(true);
                    }
                    onChange?.(next);
                }}
                onKeyDown={handleKeyDown}
            />
            {hasTools ? (
                <span className="sup-suggest__tools">
                    {allowClear && strVal && !disabled ? (
                        <IconButton
                            size="sm"
                            icon="x"
                            label="清空内容"
                            className="sup-suggest__btn"
                            onClick={(e) => {
                                e.stopPropagation();
                                onChange?.('');
                                setShowAll(true);
                            }}
                        />
                    ) : null}
                    {normalizedOptions.length > 0 && !disabled ? (
                        <IconButton
                            size="sm"
                            icon={open ? 'chevronUp' : 'chevronDown'}
                            label={open ? '收起建议项' : '展开建议项'}
                            className="sup-suggest__btn"
                            onClick={(e) => {
                                e.stopPropagation();
                                setOpen((prev) => {
                                    const next = !prev;
                                    if (next) setShowAll(true);
                                    return next;
                                });
                            }}
                        />
                    ) : null}
                </span>
            ) : null}

            {showDropdown
                ? createPortal(
                      <div
                          ref={popRef}
                          className="q-pop sup-suggest__pop"
                          role="listbox"
                          aria-label="建议候选项"
                          style={{
                              position: 'fixed',
                              left: Math.max(8, Math.min(anchorRect.left, anchorRect.vw - anchorRect.width - 8)),
                              width: Math.min(anchorRect.width, anchorRect.vw - 16),
                              maxHeight: 224,
                              overflowY: 'auto',
                              ...(anchorRect.openUp
                                  ? { bottom: anchorRect.vh - anchorRect.top + 4 }
                                  : { top: anchorRect.bottom + 4 }),
                          }}
                      >
                          {filteredOptions.map((opt, idx) => {
                              const isSel = opt.value === strVal;
                              const isHighlight = idx === activeIdx;
                              return (
                                  <button
                                      key={opt.value}
                                      type="button"
                                      role="option"
                                      aria-selected={isSel ? 'true' : 'false'}
                                      data-highlight={isHighlight ? 'true' : undefined}
                                      className="q-combo__option"
                                      onMouseDown={(ev) => ev.preventDefault()}
                                      onMouseEnter={() => setActiveIdx(idx)}
                                      onClick={() => commitOption(opt.value)}
                                  >
                                      <span>{opt.label}</span>
                                      {opt.sub ? <span className="q-combo__option-sub">{opt.sub}</span> : null}
                                  </button>
                              );
                          })}
                      </div>,
                      portalTarget,
                  )
                : null}
        </div>
    );
}

export function NumberStepper({
    value = '',
    onChange,
    min = 0,
    max = 99999,
    step = 1,
    disabled = false,
    size = 'md',
    placeholder = '',
    className = '',
    testId,
    'data-testid': dataTestId,
}) {
    const effTestId = testId || dataTestId;
    const strVal = value == null ? '' : String(value);
    const parsed = strVal.trim() === '' ? NaN : Number(strVal);
    const hasNum = Number.isFinite(parsed);

    const clamp = (n) => Math.max(min, Math.min(max, n));

    const adjust = (delta) => {
        if (disabled) return;
        const base = hasNum ? parsed : min > 0 ? min : 0;
        const next = clamp(Math.round((base + delta) * 1000) / 1000);
        onChange?.(String(next));
    };

    return (
        <div className={`sup-num-stepper ${className}`.trim()}>
            <IconButton
                size="sm"
                icon="minus"
                label="减少"
                className="sup-num-stepper__btn"
                disabled={disabled || (hasNum && parsed <= min)}
                onClick={() => adjust(-step)}
            />
            <Input
                type="text"
                inputMode="numeric"
                size={size}
                disabled={disabled}
                value={strVal}
                placeholder={placeholder}
                className="q-mono sup-num-stepper__input"
                data-testid={effTestId}
                onChange={(e) => {
                    const raw = e.target.value;
                    if (raw === '' || raw === '-' || /^-?\d*(?:\.\d*)?$/.test(raw)) {
                        onChange?.(raw);
                    }
                }}
                onBlur={() => {
                    if (!strVal.trim()) return;
                    const n = Number(strVal);
                    if (Number.isFinite(n)) {
                        const clamped = clamp(n);
                        if (String(clamped) !== strVal) {
                            onChange?.(String(clamped));
                        }
                    } else {
                        onChange?.('');
                    }
                }}
            />
            <IconButton
                size="sm"
                icon="plus"
                label="增加"
                className="sup-num-stepper__btn"
                disabled={disabled || (hasNum && parsed >= max)}
                onClick={() => adjust(step)}
            />
        </div>
    );
}

export function CollapseBox({
    open = false,
    className = '',
    children,
    testId,
    'data-testid': dataTestId,
}) {
    return (
        <div
            className={`sup-collapse ${className}`.trim()}
            data-open={open ? 'true' : 'false'}
            aria-hidden={open ? undefined : 'true'}
            data-testid={testId || dataTestId}
        >
            <div className="sup-collapse__inner">{children}</div>
        </div>
    );
}
