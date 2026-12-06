import React, { useEffect, useState } from 'react';
import { Button, DocumentSurface, EmptyState, Modal } from '@dsh-web/ui';
import { resolveSupBase } from '../../app/api.js';

function buildFullSupUrl(base, rawUrl, extraQuery = '') {
    const clean = String(rawUrl || '').trim();
    const fullPath = clean.startsWith('/api/') ? clean : `/api/supervision${clean}`;
    if (!extraQuery) return `${base}${fullPath}`;
    const sep = fullPath.includes('?') ? '&' : '?';
    return `${base}${fullPath}${sep}${extraQuery}`;
}

export function AttachmentPreviewModal({ attachment, onClose }) {
    const [fileBytes, setFileBytes] = useState(null);
    const [loading, setLoading] = useState(false);
    const [loadErr, setLoadErr] = useState('');
    const [downloadHref, setDownloadHref] = useState('');
    const [inlineHref, setInlineHref] = useState('');
    const [reloadTick, setReloadTick] = useState(0);

    const mime = String(attachment?.mime_type || '').toLowerCase();
    const fname = String(attachment?.file_name || '').toLowerCase();
    const isImage = mime.startsWith('image/') || /\.(png|jpe?g|gif|webp|bmp)$/i.test(fname);

    useEffect(() => {
        setFileBytes(null);
        setLoadErr('');
        setDownloadHref('');
        setInlineHref('');
        if (!attachment || !attachment.url) return undefined;

        const ctrl = new AbortController();
        let cancelled = false;
        setLoading(!isImage);

        (async () => {
            try {
                const base = await resolveSupBase();
                if (cancelled) return;
                const inlineUrl = buildFullSupUrl(base, attachment.url);
                const dlUrl = buildFullSupUrl(base, attachment.url, 'download=1');
                setInlineHref(inlineUrl);
                setDownloadHref(dlUrl);
                if (isImage) {
                    setLoading(false);
                    return;
                }
                const resp = await fetch(inlineUrl, {
                    credentials: 'include',
                    cache: 'no-store',
                    signal: ctrl.signal,
                });
                if (!resp.ok) {
                    const errBody = await resp.json().catch(() => ({}));
                    throw new Error(errBody?.error || `读取附件字节失败（HTTP ${resp.status}）`);
                }
                const buf = await resp.arrayBuffer();
                if (!cancelled) {
                    setFileBytes(new Uint8Array(buf));
                }
            } catch (err) {
                if (cancelled || err?.name === 'AbortError') return;
                setLoadErr(err?.message || '读取附件内容失败');
            } finally {
                if (!cancelled) setLoading(false);
            }
        })();

        return () => {
            cancelled = true;
            ctrl.abort();
        };
    }, [attachment, isImage, reloadTick]);

    if (!attachment) return null;

    return (
        <Modal
            open={Boolean(attachment)}
            size="l"
            title={attachment.file_name || '附件预览'}
            onClose={onClose}
            footer={
                <>
                    <Button variant="ghost" onClick={onClose}>关闭</Button>
                    <Button
                        variant="primary"
                        icon="download"
                        disabled={!downloadHref}
                        onClick={() => {
                            if (downloadHref) window.open(downloadHref, '_blank', 'noopener');
                        }}
                    >
                        下载原文件
                    </Button>
                </>
            }
        >
            {isImage ? (
                <div style={{ display: 'flex', justifyContent: 'center' }}>
                    {inlineHref ? (
                        <img
                            src={inlineHref}
                            alt={attachment.file_name}
                            style={{ maxWidth: '100%', maxHeight: '68vh', objectFit: 'contain', borderRadius: 'var(--q-r-md)' }}
                        />
                    ) : null}
                </div>
            ) : loading ? (
                <div className="q-subtle" style={{ padding: '32px 0', textAlign: 'center' }}>
                    正在加载《{attachment.file_name || '附件'}》在线版式视图…
                </div>
            ) : loadErr ? (
                <EmptyState
                    icon="alert"
                    title="附件预览加载失败"
                    desc={loadErr}
                    action={
                        <Button size="sm" onClick={() => setReloadTick((n) => n + 1)}>
                            重试
                        </Button>
                    }
                />
            ) : fileBytes ? (
                <div style={{ height: '68vh', minHeight: 440, display: 'flex', flexDirection: 'column' }}>
                    <DocumentSurface
                        bytes={fileBytes}
                        title={attachment.file_name || '附件预览'}
                        readOnly
                        testId="sup-attachment-doc-surface"
                    />
                </div>
            ) : null}
        </Modal>
    );
}
