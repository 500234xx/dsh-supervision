import React, { useEffect, useState } from 'react';
import { Button, Modal } from '@dsh-web/ui';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';

export function AttachmentPreviewModal({ attachment, onClose }) {
    const [extractedText, setExtractedText] = useState('');
    const [extracting, setExtracting] = useState(false);

    const mime = String(attachment?.mime_type || attachment?.content_type || '').toLowerCase();
    const fname = String(attachment?.file_name || attachment?.filename || '').toLowerCase();
    const isImage = mime.startsWith('image/');
    const isPdfOrText = mime === 'application/pdf' || mime.startsWith('text/plain');
    const isExtractableDoc =
        !isImage &&
        !isPdfOrText &&
        /\.(docx|xlsx|csv|md|txt)$/i.test(fname);

    useEffect(() => {
        setExtractedText('');
        if (!attachment || !isExtractableDoc || !attachment.url) return undefined;
        let cancelled = false;
        setExtracting(true);
        supApi(`${attachment.url}?preview_text=1`)
            .then((res) => {
                if (!cancelled) setExtractedText(res?.text || '');
            })
            .catch(() => {
                if (!cancelled) setExtractedText('');
            })
            .finally(() => {
                if (!cancelled) setExtracting(false);
            });
        return () => {
            cancelled = true;
        };
    }, [attachment, isExtractableDoc]);

    if (!attachment) return null;
    const inlineUrl = buildSupDownloadUrl(attachment.url);
    const downloadUrl = buildSupDownloadUrl(`${attachment.url}?download=1`);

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
                        onClick={() => window.open(downloadUrl, '_blank', 'noopener')}
                    >
                        下载原文件
                    </Button>
                </>
            }
        >
            {isImage ? (
                <div style={{ display: 'flex', justifyContent: 'center' }}>
                    <img
                        src={inlineUrl}
                        alt={attachment.file_name}
                        style={{ maxWidth: '100%', maxHeight: '65vh', objectFit: 'contain', borderRadius: 'var(--q-r-md)' }}
                    />
                </div>
            ) : isPdfOrText ? (
                <iframe
                    title={attachment.file_name}
                    src={inlineUrl}
                    style={{ width: '100%', height: '65vh', border: '1px solid var(--q-line)', borderRadius: 'var(--q-r-md)' }}
                />
            ) : extracting ? (
                <div className="q-subtle" style={{ padding: '24px 0', textAlign: 'center' }}>
                    正在解析文档内容供在线查阅…
                </div>
            ) : extractedText ? (
                <div
                    className="q-prose"
                    style={{
                        maxHeight: '62vh',
                        overflowY: 'auto',
                        padding: '14px 16px',
                        background: 'var(--q-surface-1)',
                        borderRadius: 'var(--q-r-md)',
                        whiteSpace: 'pre-wrap',
                    }}
                >
                    {extractedText}
                </div>
            ) : (
                <div className="q-subtle" style={{ padding: '24px 0', textAlign: 'center' }}>
                    当前文件格式（{mime || '二进制文档'}）不支持浏览器内嵌渲染，请点击右下角「下载原文件」查阅。
                </div>
            )}
        </Modal>
    );
}
