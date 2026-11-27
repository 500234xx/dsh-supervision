import React, { useMemo } from 'react';
import { Button, fmtTime } from '@dsh-web/ui';
import { buildSupDownloadUrl } from '../../../app/api.js';
import { formatBytes, uName } from '../../../lib/helpers.js';

export function AttachmentsSection({ detail, onPreview }) {
    const allFiles = useMemo(() => {
        const list = [];
        const seen = new Set();
        const push = (att, sourceLabel) => {
            if (!att || seen.has(att.id)) return;
            seen.add(att.id);
            list.push({ ...att, sourceLabel });
        };
        for (const rp of detail.reports || []) {
            for (const att of rp.attachments || []) {
                push(att, `${rp.dept_name || ''}周期进展`);
            }
        }
        for (const ch of detail.changes || []) {
            for (const att of ch.attachments || []) {
                push(att, '任务变更');
            }
        }
        for (const a of detail.assessments || []) {
            if ((a.attachments || []).length > 0) {
                for (const att of a.attachments) {
                    push(att, '任务考核');
                }
            } else if (a.file_name) {
                push(
                    {
                        id: `assess-legacy-${a.id}`,
                        file_name: a.file_name,
                        url: `/assessments/${a.id}/file`,
                        uploaded_by: a.created_by,
                        created_at: a.created_at,
                        legacyOnlyDownload: true,
                    },
                    '任务考核',
                );
            }
        }
        return list;
    }, [detail]);

    if (allFiles.length === 0) return null;

    return (
        <section style={{ display: 'flex', flexDirection: 'column', gap: 8 }}>
            <div className="q-section-head">
                <span className="q-section-title">佐证附件 · {allFiles.length} 份</span>
            </div>
            <div className="sup-flat-list">
                {allFiles.map((att) => (
                    <div key={att.id} className="sup-todo-row" style={{ cursor: 'default' }}>
                        <div style={{ minWidth: 0 }}>
                            <div className="q-cell-title">{att.file_name}</div>
                            <div className="q-cell-meta">
                                <span>{att.sourceLabel}</span>
                                {att.file_size ? (
                                    <>
                                        <span>·</span>
                                        <span>{formatBytes(att.file_size)}</span>
                                    </>
                                ) : null}
                                {att.uploaded_by ? (
                                    <>
                                        <span>·</span>
                                        <span>{uName(att.uploaded_by)} 上传于 {fmtTime(att.created_at)}</span>
                                    </>
                                ) : null}
                            </div>
                        </div>
                        <div style={{ display: 'flex', gap: 6 }}>
                            {!att.legacyOnlyDownload ? (
                                <Button size="sm" variant="ghost" icon="eye" onClick={() => onPreview(att)}>
                                    预览
                                </Button>
                            ) : null}
                            <Button
                                size="sm"
                                variant="secondary"
                                icon="download"
                                onClick={() => {
                                    const dlPath = String(att.url || '').includes('?')
                                        ? `${att.url}&download=1`
                                        : `${att.url}?download=1`;
                                    window.open(buildSupDownloadUrl(dlPath), '_blank', 'noopener');
                                }}
                            >
                                下载
                            </Button>
                        </div>
                    </div>
                ))}
            </div>
        </section>
    );
}
