import React, { useCallback, useEffect, useState } from 'react';
import { Button, Input, useToast } from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { supApi } from '../../app/api.js';
import { todayIsoCn } from '../../lib/status.js';
import { MReportList } from './MReportList.jsx';
import { MReportEditor } from './MReportEditor.jsx';

export function MReportView() {
    const { me, refreshTick, reload, jumpMReportId, setJumpMReportId } = useSupData();
    const toast = useToast();

    const [month, setMonth] = useState(() => todayIsoCn().slice(0, 7));
    const [items, setItems] = useState([]);
    const [loading, setLoading] = useState(true);
    const [issueBusy, setIssueBusy] = useState(false);
    const [urgeAllBusy, setUrgeAllBusy] = useState(false);
    const [urgingId, setUrgingId] = useState(null);
    const [editorId, setEditorId] = useState(null);

    const isInspector = Boolean(me?.inspector);

    const loadList = useCallback(async () => {
        setLoading(true);
        try {
            const qs = month ? `?month=${encodeURIComponent(month)}` : '';
            const res = await supApi(`/mreports${qs}`);
            setItems(res.items || []);
        } catch (err) {
            toast?.(err.message || '加载周月报列表失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [month, toast]);

    useEffect(() => {
        loadList();
    }, [loadList, refreshTick]);

    useEffect(() => {
        if (jumpMReportId) {
            setEditorId(jumpMReportId);
            setJumpMReportId(null);
        }
    }, [jumpMReportId, setJumpMReportId]);

    const handleCreateIssue = async () => {
        if (!month) return;
        setIssueBusy(true);
        try {
            await supApi('/mreport/issues', { method: 'POST', body: { month } });
            toast?.(`已发起 ${month} 期各部门周月报`);
            await loadList();
        } catch (err) {
            toast?.(err.message || '发起月报期次失败', 'danger');
        } finally {
            setIssueBusy(false);
        }
    };

    const handleUrgeAll = async () => {
        setUrgeAllBusy(true);
        try {
            const res = await supApi('/mreport/urge-all', { method: 'POST', body: { month } });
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
                <div style={{ display: 'flex', alignItems: 'center', gap: 12 }}>
                    <span style={{ fontSize: 'var(--q-fs-body-sm)', color: 'var(--q-text-2)' }}>汇报月份</span>
                    <Input
                        type="month"
                        value={month}
                        onChange={(e) => setMonth(e.target.value)}
                        style={{ width: 168 }}
                        data-testid="sup-mr-month"
                    />
                </div>

                {isInspector ? (
                    <div style={{ display: 'flex', gap: 8 }}>
                        <Button
                            variant="secondary"
                            busy={urgeAllBusy}
                            disabled={items.every((i) => i.status === 'submitted') || items.length === 0}
                            onClick={handleUrgeAll}
                            data-testid="sup-mr-urge-all"
                        >
                            催办未交部门
                        </Button>
                        <Button
                            variant="primary"
                            icon="plus"
                            busy={issueBusy}
                            onClick={handleCreateIssue}
                            data-testid="sup-mr-issue-create"
                        >
                            发起本期月报
                        </Button>
                    </div>
                ) : null}
            </div>

            <MReportList
                items={items}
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
                    onSavedList={async () => {
                        await Promise.all([loadList(), reload()]);
                    }}
                />
            ) : null}
        </div>
    );
}
