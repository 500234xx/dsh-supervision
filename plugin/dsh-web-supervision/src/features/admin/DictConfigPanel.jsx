import React, { useMemo, useState } from 'react';
import {
    Button,
    DataTable,
    Field,
    FileDropzone,
    HelpTip,
    IconButton,
    Input,
    Modal,
    NumberStepper,
    SearchInput,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';

export function DictConfigPanel() {
    const { dictItems, reload } = useSupData();
    const toast = useToast();
    const [kw, setKw] = useState('');
    const [l1, setL1] = useState('');
    const [l2, setL2] = useState('');
    const [l3, setL3] = useState('');
    const [sortNo, setSortNo] = useState('100');
    const [busy, setBusy] = useState(false);

    // 在线编辑词条弹窗状态
    const [editRow, setEditRow] = useState(null);
    const [editL1, setEditL1] = useState('');
    const [editL2, setEditL2] = useState('');
    const [editL3, setEditL3] = useState('');
    const [editSortNo, setEditSortNo] = useState('100');
    const [editBusy, setEditBusy] = useState(false);
    const [deletingId, setDeletingId] = useState(null);

    const filtered = useMemo(() => {
        const q = kw.trim().toLowerCase();
        if (!q) return dictItems || [];
        return (dictItems || []).filter((d) =>
            `${d.l1_name || ''} ${d.l2_name || ''} ${d.l3_name || ''}`.toLowerCase().includes(q),
        );
    }, [dictItems, kw]);

    const dictPag = usePagination(filtered, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: kw,
    });

    const handleAdd = async (e) => {
        e.preventDefault();
        if (!l1.trim() || !l2.trim()) {
            toast?.('Ⅰ级分类与Ⅱ级分类均不能为空', 'danger');
            return;
        }
        setBusy(true);
        try {
            await supApi('/dict', {
                method: 'POST',
                body: {
                    l1_name: l1.trim(),
                    l2_name: l2.trim(),
                    l3_name: l3.trim(),
                    sort_no: Number(sortNo) || 100,
                },
            });
            setL3('');
            toast?.('已新增分类词条');
            await reload();
        } catch (err) {
            toast?.(err.message || '新增失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const openEdit = (row) => {
        setEditRow(row);
        setEditL1(row.l1_name || '');
        setEditL2(row.l2_name || '');
        setEditL3(row.l3_name || '');
        setEditSortNo(String(row.sort_no ?? 100));
    };

    const handleSaveEdit = async () => {
        if (!editRow) return;
        if (!editL1.trim() || !editL2.trim()) {
            toast?.('Ⅰ级分类与Ⅱ级分类均不能为空', 'danger');
            return;
        }
        setEditBusy(true);
        try {
            await supApi(`/dict/${editRow.id}`, {
                method: 'PATCH',
                body: {
                    l1_name: editL1.trim(),
                    l2_name: editL2.trim(),
                    l3_name: editL3.trim(),
                    sort_no: Number(editSortNo) || 100,
                },
            });
            setEditRow(null);
            toast?.('已更新分类词条');
            await reload();
        } catch (err) {
            toast?.(err.message || '更新词条失败', 'danger');
        } finally {
            setEditBusy(false);
        }
    };

    const handleDelete = async (id) => {
        if (deletingId) return;
        setDeletingId(id);
        try {
            await supApi(`/dict/${id}`, { method: 'DELETE' });
            toast?.('已删除词条');
            await reload();
        } catch (err) {
            toast?.(err.message || '删除失败', 'danger');
        } finally {
            setDeletingId(null);
        }
    };

    const handleImport = async (files) => {
        const file = files?.[0];
        if (!file) return;
        setBusy(true);
        try {
            const fd = new FormData();
            fd.append('file', file);
            const res = await supApi('/dict/import', { method: 'POST', body: fd });
            toast?.(`导入完成：新增 ${res.added} 条，更新 ${res.updated} 条`);
            await reload();
        } catch (err) {
            toast?.(err.message || '导入词库失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const columns = useMemo(
        () => [
            { key: 'l1_name', title: 'Ⅰ级分类', width: '22%' },
            { key: 'l2_name', title: 'Ⅱ级分类', width: '26%' },
            {
                key: 'l3_name',
                title: 'Ⅲ级分类',
                render: (row) => (row.l3_name ? <span>{row.l3_name}</span> : <span className="q-muted">—</span>),
            },
            {
                key: 'sort_no',
                title: '排序号',
                align: 'right',
                width: 96,
                render: (row) => <span className="q-mono">{row.sort_no}</span>,
            },
            {
                key: 'actions',
                title: '操作',
                width: 112,
                isActions: true,
                render: (row) => (
                    <div className="q-actions">
                        <IconButton
                            icon="pencil"
                            label="编辑词条"
                            size="sm"
                            onClick={() => openEdit(row)}
                        />
                        <IconButton
                            icon="trash"
                            label="删除词条"
                            size="sm"
                            disabled={deletingId === row.id}
                            onClick={() => handleDelete(row.id)}
                        />
                    </div>
                ),
            },
        ],
        [deletingId],
    );

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-dict-admin">
            <div className="sup-subhead">
                <div className="sup-title-with-help">
                    <div className="q-section-title">一、二、三级标准分类词库</div>
                    <HelpTip text="供督办专责手工立项三级级联联想与纪要智能抽取自动归类使用；支持在线新增、编辑及下载标准模板批量更新。" />
                </div>
                <Button
                    size="sm"
                    variant="secondary"
                    icon="download"
                    onClick={() => window.open(buildSupDownloadUrl('/dict/template'), '_blank', 'noopener')}
                >
                    下载导入模板
                </Button>
            </div>

            <form
                onSubmit={handleAdd}
                style={{ display: 'flex', alignItems: 'flex-end', gap: 10, flexWrap: 'wrap' }}
            >
                <Field label="Ⅰ级分类" required>
                    <Input value={l1} onChange={(e) => setL1(e.target.value)} placeholder="如：信息" />
                </Field>
                <Field label="Ⅱ级分类" required>
                    <Input value={l2} onChange={(e) => setL2(e.target.value)} placeholder="如：人工智能规模化应用" />
                </Field>
                <Field label="Ⅲ级分类（可选）">
                    <Input value={l3} onChange={(e) => setL3(e.target.value)} placeholder="如：智能运检" />
                </Field>
                <Field label="排序号">
                    <NumberStepper
                        value={sortNo}
                        onChange={setSortNo}
                        step={10}
                        testId="sup-dict-sort-no"
                    />
                </Field>
                <Button type="submit" variant="primary" icon="plus" busy={busy}>
                    新增词条
                </Button>
            </form>

            <FileDropzone
                label="上传 Excel 批量导入或更新一二三级标准分类词库"
                accept=".xlsx"
                disabled={busy}
                onFiles={handleImport}
            />

            <SearchInput
                value={kw}
                onChange={setKw}
                placeholder="筛选Ⅰ级、Ⅱ级或Ⅲ级分类名称…"
                className="sup-search"
                data-testid="sup-dict-search"
            />

            <DataTable
                columns={columns}
                rows={dictPag.pageItems}
                rowKey="id"
                compact
                emptyTitle="词库当前为空"
                emptyDesc="可在上方新增词条，或上传标准模板批量导入。"
                ariaLabel="标准分类词库列表"
            />
            <Pagination
                total={dictPag.total}
                page={dictPag.page}
                pageSize={dictPag.pageSize}
                pageSizeOptions={dictPag.pageSizeOptions}
                onPageChange={dictPag.setPage}
                onPageSizeChange={dictPag.setPageSize}
                testId="sup-dict-pagination"
            />

            <Modal
                open={Boolean(editRow)}
                size="s"
                title="编辑分类词条"
                onClose={() => setEditRow(null)}
                footer={
                    <>
                        <Button variant="ghost" onClick={() => setEditRow(null)}>取消</Button>
                        <Button variant="primary" busy={editBusy} onClick={handleSaveEdit} data-testid="sup-dict-edit-save">
                            保存修改
                        </Button>
                    </>
                }
            >
                <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                    <Field label="Ⅰ级分类" required>
                        <Input value={editL1} onChange={(e) => setEditL1(e.target.value)} />
                    </Field>
                    <Field label="Ⅱ级分类" required>
                        <Input value={editL2} onChange={(e) => setEditL2(e.target.value)} />
                    </Field>
                    <Field label="Ⅲ级分类（可选）">
                        <Input value={editL3} onChange={(e) => setEditL3(e.target.value)} />
                    </Field>
                    <Field label="排序号">
                        <NumberStepper
                            value={editSortNo}
                            onChange={setEditSortNo}
                            step={10}
                            testId="sup-dict-edit-sort-no"
                        />
                    </Field>
                </div>
            </Modal>
        </div>
    );
}
