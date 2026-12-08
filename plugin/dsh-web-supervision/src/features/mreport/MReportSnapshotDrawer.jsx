// 周月报期次快照时间线与一键回滚抽屉（提交 / 退回 / 合并 / 回滚全节点留痕、JSON 备份下载与二次确认回滚）
import React, { useCallback, useEffect, useState } from 'react';
import {
    Button,
    Drawer,
    EmptyState,
    HelpTip,
    StatusDot,
    TableSkeleton,
    fmtTime,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { uName } from '../../lib/helpers.js';

const SNAPSHOT_TYPE_META = {
    submit: { label: '提交', fullLabel: '部门提交', tone: 'active' },
    reject: { label: '退回', fullLabel: '退回重编', tone: 'danger' },
    merge: { label: '合并', fullLabel: '合并总表', tone: 'done' },
    rollback: { label: '回滚', fullLabel: '快照回滚', tone: 'warn' },
};

export function MReportSnapshotDrawer({
    open,
    periodType = 'monthly',
    periodKey = '',
    periodCaption = '',
    onClose,
    onRolledBack,
}) {
    const toast = useToast();
    const confirm = useConfirm();
    const [loading, setLoading] = useState(true);
    const [err, setErr] = useState('');
    const [snapshots, setSnapshots] = useState([]);
    const [rollingId, setRollingId] = useState(null);

    const loadSnapshots = useCallback(async () => {
        if (!open || !periodKey) return;
        setLoading(true);
        setErr('');
        try {
            const qs = new URLSearchParams({
                period_type: periodType,
                period: periodKey,
            });
            const res = await supApi(`/mreport/snapshots?${qs.toString()}`);
            setSnapshots(res.snapshots || res.items || []);
        } catch (e) {
            setErr(e.message || '加载期次快照历史失败');
        } finally {
            setLoading(false);
        }
    }, [open, periodType, periodKey]);

    useEffect(() => {
        if (open) {
            loadSnapshots();
        }
    }, [open, loadSnapshots]);

    const handleDownloadBackup = (snapId) => {
        window.open(
            buildSupDownloadUrl(`/mreport/snapshots/${snapId}/download`),
            '_blank',
            'noopener',
        );
    };

    const handleRollback = async (snap) => {
        const typeMeta = SNAPSHOT_TYPE_META[snap.snapshot_type] || {
            label: snap.snapshot_type || '快照',
            fullLabel: snap.snapshot_type || '快照',
        };
        if (confirm) {
            const ok = await confirm({
                title: '确认回滚到此期次快照？',
                body: `即将把当前期次（${periodCaption || periodKey}）的全部部门汇报正文、附表进展及合并状态恢复至「${typeMeta.fullLabel}${snap.summary ? ` · ${snap.summary}` : ''}」（${fmtTime(snap.created_at)}）。回滚过程将自动留存一条回滚记录。`,
                confirmText: '确认回滚',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }

        setRollingId(snap.id);
        try {
            await supApi(`/mreport/snapshots/${snap.id}/rollback`, {
                method: 'POST',
                body: {
                    period_type: periodType,
                    period: periodKey,
                },
            });
            toast?.('已回滚至所选期次快照');
            await loadSnapshots();
            if (onRolledBack) await onRolledBack();
        } catch (e) {
            toast?.(e.message || '快照回滚失败', 'danger');
        } finally {
            setRollingId(null);
        }
    };

    const isWeekly = periodType === 'weekly';

    return (
        <Drawer
            open={open}
            size="m"
            eyebrow={`${periodCaption || periodKey} · 版本备份与回滚`}
            title={
                <span className="sup-title-with-help">
                    <span>{`期次快照历史（${isWeekly ? '周报' : '月报'}）`}</span>
                    <HelpTip text="系统在部门正式提交、专责退回重编、执行跨部门合并及快照回滚四个关键节点自动保存完整期次数据快照，支持随时下载备份或一键回滚。" />
                </span>
            }
            tools={
                <Button
                    size="sm"
                    variant="secondary"
                    icon="refresh"
                    disabled={loading || rollingId != null}
                    onClick={loadSnapshots}
                    data-testid="sup-mr-snapshots-refresh-btn"
                >
                    刷新
                </Button>
            }
            footer={
                <>
                    <span className="q-subtle">{`共记录 ${snapshots.length} 个关键节点快照`}</span>
                    <div style={{ flex: 1 }} />
                    <Button variant="ghost" onClick={onClose}>
                        关闭
                    </Button>
                </>
            }
            onClose={onClose}
            testId="sup-mreport-snapshot-drawer"
        >
            {loading && snapshots.length === 0 ? (
                <TableSkeleton rows={4} />
            ) : err ? (
                <EmptyState
                    icon="alert"
                    title="快照历史加载失败"
                    desc={err}
                    action={
                        <Button size="sm" onClick={loadSnapshots}>
                            重试
                        </Button>
                    }
                />
            ) : snapshots.length === 0 ? (
                <EmptyState
                    icon="history"
                    title="当前期次暂无历史快照"
                    desc="当有部门提交汇报、专责退回重编或执行合并总表后，系统将自动在此生成期次快照。"
                />
            ) : (
                <div className="sup-mr-snap-list" data-testid="sup-mr-snapshot-list">
                    {snapshots.map((s, idx) => {
                        const meta = SNAPSHOT_TYPE_META[s.snapshot_type] || {
                            label: s.snapshot_type || '快照',
                            fullLabel: s.snapshot_type || '期次快照',
                            tone: 'idle',
                        };
                        const actorName = s.created_by_name || uName(s.created_by);
                        return (
                            <div
                                key={s.id}
                                className="sup-mr-snap-card sup-card-interactive sup-stagger-item"
                                style={{ '--sup-i': idx }}
                                data-testid={`sup-mr-snap-row-${s.id}`}
                            >
                                <div style={{ display: 'flex', flexDirection: 'column', gap: 6, minWidth: 0, flex: 1 }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 10, flexWrap: 'wrap' }}>
                                        <StatusDot tone={meta.tone} label={meta.label} />
                                        <span className="q-cell-title">
                                            {s.summary || meta.fullLabel}
                                        </span>
                                    </div>
                                    <div className="q-cell-meta">
                                        <span className="sup-meta-seg q-mono">{`#${s.id}`}</span>
                                        <span className="sup-meta-seg">{`操作人：${actorName}`}</span>
                                        <span className="sup-meta-seg">{fmtTime(s.created_at)}</span>
                                    </div>
                                </div>

                                <div className="q-actions">
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        icon="download"
                                        disabled={rollingId != null}
                                        onClick={() => handleDownloadBackup(s.id)}
                                        data-testid={`sup-mr-snap-download-${s.id}`}
                                    >
                                        下载备份
                                    </Button>
                                    <Button
                                        size="sm"
                                        variant="secondary"
                                        icon="history"
                                        busy={rollingId === s.id}
                                        disabled={rollingId != null && rollingId !== s.id}
                                        onClick={() => handleRollback(s)}
                                        data-testid={`sup-mr-snap-rollback-${s.id}`}
                                    >
                                        回滚到此快照
                                    </Button>
                                </div>
                            </div>
                        );
                    })}
                </div>
            )}
        </Drawer>
    );
}
