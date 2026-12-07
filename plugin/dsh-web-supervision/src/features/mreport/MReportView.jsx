// 周报 + 月报双周期自动就绪工作台（移除手动发起按钮，纯中文月份/周次切换，本部门与有事项部门自动置顶）
import React, { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Button, Segmented, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { todayIsoCn } from '../../lib/status.js';
import {
    currentIsoWeekCn,
    formatIsoWeekCompact,
    MonthPickerCn,
    WeekPickerCn,
} from '../../shared/ChineseDateInputs.jsx';
import { MReportEditor } from './MReportEditor.jsx';
import { MReportList, reportCanUrge, reportItemCount, reportMatchesPeriod } from './MReportList.jsx';

function selectedPeriodCaption(periodType, periodKey) {
    if (periodType === 'weekly') return formatIsoWeekCompact(periodKey);
    const m = /^(\d{4})-(\d{2})$/.exec(String(periodKey || '').trim());
    if (m) return `${Number(m[1])}年${Number(m[2])}月`;
    return String(periodKey || '');
}

export function MReportView() {
    const { me, refreshTick, reload, openTask, jumpMReportId, setJumpMReportId } = useSupData();
    const toast = useToast();

    const [periodType, setPeriodType] = useState('monthly'); // 'monthly' | 'weekly'
    const [monthPeriod, setMonthPeriod] = useState(() => todayIsoCn().slice(0, 7));
    const [weekPeriod, setWeekPeriod] = useState(() => currentIsoWeekCn());
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(true);
    const [urgeAllBusy, setUrgeAllBusy] = useState(false);
    const [urgingId, setUrgingId] = useState(null);
    const [editorId, setEditorId] = useState(null);
    const listSeq = useRef(0);

    const isInspector = Boolean(me?.inspector);
    const activePeriod = periodType === 'weekly' ? weekPeriod : monthPeriod;
    const periodCaption = selectedPeriodCaption(periodType, activePeriod);

    const loadList = useCallback(async () => {
        const seq = ++listSeq.current;
        const requestedType = periodType;
        const requestedPeriod = activePeriod;
        setLoading(true);
        try {
            const params = new URLSearchParams();
            params.set('period_type', requestedType);
            if (requestedPeriod) params.set('period', requestedPeriod);
            const res = await supApi(`/mreports?${params.toString()}`);
            if (seq !== listSeq.current) return;
            const responseType = res.period_type || requestedType;
            const responsePeriod = String(res.period || res.month || requestedPeriod);
            if (responseType !== requestedType || responsePeriod !== requestedPeriod) {
                setItems([]);
                return;
            }
            const rows = (res.items || []).filter((row) =>
                reportMatchesPeriod(row, requestedType, requestedPeriod),
            );
            setItems(rows);
        } catch (err) {
            if (seq !== listSeq.current) return;
            toast?.(err.message || '加载周月报列表失败', 'danger');
        } finally {
            if (seq === listSeq.current) setLoading(false);
        }
    }, [periodType, activePeriod, toast]);

    useEffect(() => {
        loadList();
    }, [loadList, refreshTick]);

    useEffect(() => {
        if (jumpMReportId) {
            setEditorId(jumpMReportId);
            setJumpMReportId(null);
        }
    }, [jumpMReportId, setJumpMReportId]);

    const visibleItems = useMemo(
        () => items.filter((row) => reportMatchesPeriod(row, periodType, activePeriod)),
        [items, periodType, activePeriod],
    );
    const urgeableItems = useMemo(() => visibleItems.filter((row) => reportCanUrge(row)), [visibleItems]);
    const periodHasItems = visibleItems.some((row) => reportItemCount(row) > 0);

    const selectPeriodType = (next) => {
        if (next === periodType) return;
        setLoading(true);
        setPeriodType(next);
    };
    const selectMonth = (next) => {
        setLoading(true);
        setMonthPeriod(next);
    };
    const selectWeek = (next) => {
        setLoading(true);
        setWeekPeriod(next);
    };

    const handleUrgeAll = async () => {
        if (!urgeableItems.length) return;
        setUrgeAllBusy(true);
        try {
            const res = await supApi('/mreport/urge-all', {
                method: 'POST',
                body: {
                    period_type: periodType,
                    period: activePeriod,
                    month: activePeriod,
                },
            });
            const n = Number(res.urged_count || 0);
            toast?.(n > 0 ? `已向 ${n} 个未提交部门发送催办提醒` : '本期没有可催办的承办事项');
            await loadList();
        } catch (err) {
            toast?.(err.message || '批量催办失败', 'danger');
        } finally {
            setUrgeAllBusy(false);
        }
    };

    const handleUrgeSingle = async (id) => {
        setUrgingId(id);
        try {
            await supApi(`/mreports/${id}/urge`, { method: 'POST', body: {} });
            toast?.('已发送催办提醒');
            await loadList();
        } catch (err) {
            toast?.(err.message || '催办失败', 'danger');
        } finally {
            setUrgingId(null);
        }
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-view-body-mreport">
            <div className="sup-subhead">
                <div style={{ display: 'flex', alignItems: 'center', gap: 12, flexWrap: 'wrap' }}>
                    <Segmented
                        items={[
                            { value: 'monthly', label: '月报', testId: 'sup-mr-tab-monthly' },
                            { value: 'weekly', label: '周报', testId: 'sup-mr-tab-weekly' },
                        ]}
                        value={periodType}
                        onChange={selectPeriodType}
                        testId="sup-mr-period-type"
                    />

                    {periodType === 'monthly' ? (
                        <MonthPickerCn
                            value={monthPeriod}
                            onChange={selectMonth}
                            testId="sup-mr-month"
                        />
                    ) : (
                        <WeekPickerCn
                            value={weekPeriod}
                            onChange={selectWeek}
                            testId="sup-mr-week"
                        />
                    )}

                    <span className="q-subtle" data-testid="sup-mr-period-caption">
                        {`当前期次 ${periodCaption} · 系统已按各部门在办事项自动汇总附表，点击本部门行「编写」即可智能汇编正文、在线版式微调并导出公文 Word。`}
                    </span>
                </div>

                {isInspector ? (
                    <Button
                        variant="secondary"
                        busy={urgeAllBusy}
                        disabled={urgeableItems.length === 0}
                        onClick={handleUrgeAll}
                        data-testid="sup-mr-urge-all"
                    >
                        一键催办未交部门
                    </Button>
                ) : null}
            </div>

            {!loading && visibleItems.length > 0 && !periodHasItems ? (
                <div className="q-subtle" data-testid="sup-mr-nothing-to-urge">
                    本期各部门均无承办事项，无需催办。
                </div>
            ) : null}

            <MReportList
                items={visibleItems}
                periodType={periodType}
                periodKey={activePeriod}
                me={me}
                loading={loading}
                isInspector={isInspector}
                onOpenEditor={setEditorId}
                onUrgeSingle={handleUrgeSingle}
                urgingId={urgingId}
                emptyTitle="本期暂无承办事项"
                emptyDesc="当前期次没有可催办的部门汇报。切换期次后只显示该期已就绪的草稿。"
            />

            {editorId ? (
                <MReportEditor
                    reportId={editorId}
                    me={me}
                    onClose={() => setEditorId(null)}
                    onOpenTask={openTask}
                    onSavedList={async () => {
                        await Promise.all([loadList(), reload()]);
                    }}
                />
            ) : null}
        </div>
    );
}
