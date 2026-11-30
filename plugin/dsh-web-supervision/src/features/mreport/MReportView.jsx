// 周报 + 月报双周期自动就绪工作台（移除手动发起按钮，纯中文月份/周次切换，本部门与有事项部门自动置顶）
import React, { useCallback, useEffect, useState } from 'react';
import { Button, Segmented, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { todayIsoCn } from '../../lib/status.js';
import { currentIsoWeekCn, MonthPickerCn, WeekPickerCn } from '../../shared/ChineseDateInputs.jsx';
import { MReportList } from './MReportList.jsx';
import { MReportEditor } from './MReportEditor.jsx';

export function MReportView() {
    const { me, refreshTick, reload, openTask, jumpMReportId, setJumpMReportId } = useSupData();
    const toast = useToast();

    const [periodType, setPeriodType] = useState('monthly'); // 'monthly' | 'weekly'
    const [monthPeriod, setMonthPeriod] = useState(() => todayIsoCn().slice(0, 7));
    const [weekPeriod, setWeekPeriod] = useState(() => currentIsoWeekCn());
    const [periodLabel, setPeriodLabel] = useState('');
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(true);
    const [urgeAllBusy, setUrgeAllBusy] = useState(false);
    const [urgingId, setUrgingId] = useState(null);
    const [editorId, setEditorId] = useState(null);

    const isInspector = Boolean(me?.inspector);
    const activePeriod = periodType === 'weekly' ? weekPeriod : monthPeriod;

    const loadList = useCallback(async () => {
        setLoading(true);
        try {
            const params = new URLSearchParams();
            params.set('period_type', periodType);
            if (activePeriod) params.set('period', activePeriod);
            const res = await supApi(`/mreports?${params.toString()}`);
            setItems(res.items || []);
            setPeriodLabel(res.period_label || '');
        } catch (err) {
            toast?.(err.message || '加载周月报列表失败', 'danger');
        } finally {
            setLoading(false);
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

    const handleUrgeAll = async () => {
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
            toast?.(`已向 ${res.urged_count || 0} 个未提交部门发送催办提醒`);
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
                        onChange={setPeriodType}
                        testId="sup-mr-period-type"
                    />

                    {periodType === 'monthly' ? (
                        <MonthPickerCn
                            value={monthPeriod}
                            onChange={setMonthPeriod}
                            testId="sup-mr-month"
                        />
                    ) : (
                        <WeekPickerCn
                            value={weekPeriod}
                            onChange={setWeekPeriod}
                            testId="sup-mr-week"
                        />
                    )}

                    <span className="q-subtle">
                        各部门本期草稿已自动就绪，本部门及有督办事项部门默认置顶
                    </span>
                </div>

                {isInspector ? (
                    <Button
                        variant="secondary"
                        busy={urgeAllBusy}
                        disabled={items.every((i) => i.status === 'submitted') || items.length === 0}
                        onClick={handleUrgeAll}
                        data-testid="sup-mr-urge-all"
                    >
                        一键催办未交部门
                    </Button>
                ) : null}
            </div>

            <MReportList
                items={items}
                periodType={periodType}
                periodLabel={periodLabel}
                me={me}
                loading={loading}
                isInspector={isInspector}
                onOpenEditor={setEditorId}
                onUrgeSingle={handleUrgeSingle}
                urgingId={urgingId}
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
