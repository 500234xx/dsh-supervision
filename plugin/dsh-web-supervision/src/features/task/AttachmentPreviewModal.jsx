import React from 'react';
import { Button, Modal } from '@dsh-web/ui';
import { buildSupDownloadUrl } from '../../app/api.js';

export function AttachmentPreviewModal({ attachment, onClose }) {
    if (!attachment) return null;
    const mime = String(attachment.mime_type || attachment.content_type || '').toLowerCase();
    const inlineUrl = buildSupDownloadUrl(attachment.url);
    const downloadUrl = buildSupDownloadUrl(`${attachment.url}?download=1`);

    const isImage = mime.startsWith('image/');
    const isPdfOrText = mime === 'application/pdf' || mime.startsWith('text/plain');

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
            ) : (
                <div className="q-subtle" style={{ padding: '24px 0', textAlign: 'center' }}>
                    当前文件格式（{mime || '二进制文档'}）不支持浏览器安全内嵌渲染，请点击右下角「下载原文件」查阅。
                </div>
            )}
        </Modal>
    );
}
