import React, { useEffect, useRef, useState } from 'react';
import { Button, DocumentSurface, EmptyState, Modal, TableSkeleton, useToast } from '@dsh-web/ui';
import {
    buildSupDownloadUrl,
    resolveSupBase,
    sanitizeErrorMessage,
    supFetchBytes,
} from '../../app/api.js';
import { downloadBytesAsFile } from '../../lib/helpers.js';

function appendQuery(rawPath, extraQuery) {
    const clean = String(rawPath || '').trim();
    if (!extraQuery) return clean;
    const sep = clean.includes('?') ? '&' : '?';
    return `${clean}${sep}${extraQuery}`;
}

export function AttachmentPreviewModal({ attachment, onClose }) {
    const toast = useToast();
    const attEditorRef = useRef(null);
    const [fileBytes, setFileBytes] = useState(null);
    const [loading, setLoading] = useState(false);
    const [loadErr, setLoadErr] = useState('');
    const [imgErr, setImgErr] = useState(false);
    const [downloadHref, setDownloadHref] = useState('');
    const [inlineHref, setInlineHref] = useState('');
    const [reloadTick, setReloadTick] = useState(0);
    const [dlBusy, setDlBusy] = useState(false);

    const mime = String(attachment?.mime_type || '').toLowerCase();
    const fname = String(attachment?.file_name || '').toLowerCase();
    const isImage = mime.startsWith('image/') || /\.(png|jpe?g|gif|webp|bmp)$/i.test(fname);

    useEffect(() => {
        setFileBytes(null);
        setLoadErr('');
        setImgErr(false);
        setDownloadHref('');
        setInlineHref('');
        if (!attachment || !attachment.url) return undefined;

        const ctrl = new AbortController();
        let cancelled = false;
        setLoading(!isImage);

        (async () => {
            try {
                if (isImage) {
                    await resolveSupBase();
                    if (cancelled) return;
                    setInlineHref(buildSupDownloadUrl(attachment.url));
                    setDownloadHref(buildSupDownloadUrl(appendQuery(attachment.url, 'download=1')));
                    setLoading(false);
                    return;
                }
                const bytes = await supFetchBytes(attachment.url, { signal: ctrl.signal });
                if (!cancelled) {
                    setInlineHref(buildSupDownloadUrl(attachment.url));
                    setDownloadHref(buildSupDownloadUrl(appendQuery(attachment.url, 'download=1')));
                    setFileBytes(bytes);
                }
            } catch (err) {
                if (cancelled || err?.name === 'AbortError') return;
                setDownloadHref(buildSupDownloadUrl(appendQuery(attachment.url, 'download=1')));
                setLoadErr(sanitizeErrorMessage(err, '读取附件内容失败，请点击重试'));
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
                        busy={dlBusy}
                        disabled={!downloadHref && !fileBytes}
                        onClick={async () => {
                            if (attEditorRef.current?.dirty) {
                                setDlBusy(true);
                                try {
                                    const outBytes = await attEditorRef.current.flush();
                                    downloadBytesAsFile(
                                        outBytes,
                                        attachment.file_name || '附件',
                                        attachment.mime_type || 'application/octet-stream',
                                    );
                                    return;
                                } catch (err) {
                                    toast?.(sanitizeErrorMessage(err, '导出修订版附件失败'), 'danger');
                                    return;
                                } finally {
                                    setDlBusy(false);
                                }
                            }
                            if (downloadHref) window.open(downloadHref, '_blank', 'noopener');
                        }}
                    >
                        下载文件
                    </Button>
                </>
            }
        >
            {isImage ? (
                imgErr ? (
                    <EmptyState
                        icon="alert"
                        title="图片预览加载失败"
                        desc="未能直接渲染该图片附件，可尝试重新加载或点击右下角下载到本地查看。"
                        action={
                            <Button
                                size="sm"
                                onClick={() => {
                                    setImgErr(false);
                                    setReloadTick((n) => n + 1);
                                }}
                            >
                                重试
                            </Button>
                        }
                    />
                ) : (
                    <div style={{ display: 'flex', justifyContent: 'center' }}>
                        {inlineHref ? (
                            <img
                                src={inlineHref}
                                alt={attachment.file_name}
                                onError={() => setImgErr(true)}
                                style={{ maxWidth: '100%', maxHeight: '68vh', objectFit: 'contain', borderRadius: 'var(--q-r-md)' }}
                            />
                        ) : null}
                    </div>
                )
            ) : loading ? (
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12, padding: '12px 0' }}>
                    <div className="q-subtle" style={{ textAlign: 'center' }}>
                        正在加载《{attachment.file_name || '附件'}》在线版式视图…
                    </div>
                    <TableSkeleton rows={5} />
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
                <div
                    style={{
                        height: 'calc(100vh - var(--q-top-banner-h, 0px) - 240px)',
                        minHeight: 400,
                        display: 'flex',
                        flexDirection: 'column',
                    }}
                >
                    <DocumentSurface
                        bytes={fileBytes}
                        title={attachment.file_name || '附件预览'}
                        editorRef={attEditorRef}
                        testId="sup-attachment-doc-surface"
                    />
                </div>
            ) : null}
        </Modal>
    );
}
