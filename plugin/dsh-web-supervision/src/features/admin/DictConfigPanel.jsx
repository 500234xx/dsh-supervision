// 业务分类词库管理（一 → 二 → 三级树形默认全部展开，支持各级直接增、删、改与 Excel 批量维护）
import React, { useMemo, useState } from 'react';
import {
    Button,
    EmptyState,
    Field,
    FileDropzone,
    HelpTip,
    IconButton,
    Input,
    Modal,
    NumberStepper,
    SearchInput,
    Tag,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { useSupData } from '../../app/DataProvider.jsx';
import { buildSupDownloadUrl, supApi } from '../../app/api.js';
import { Pagination, usePagination } from '../../shared/Pagination.jsx';

export function DictConfigPanel() {
    const { dictItems, reload } = useSupData();
    const toast = useToast();
    const confirm = useConfirm();

    const [kw, setKw] = useState('');
    const [busy, setBusy] = useState(false);
    const [importOpen, setImportOpen] = useState(false);

    // 新增 / 编辑弹窗（支持单条词条、新增子级、重命名一级/二级节点）
    const [modalState, setModalState] = useState(null);
    // modalState:
    // { mode: 'create', l1, l2, l3, sortNo, lockL1, lockL2 }
    // { mode: 'edit_item', id, l1, l2, l3, sortNo }
    // { mode: 'rename_l1', oldL1, newL1 }
    // { mode: 'rename_l2', l1, oldL2, newL2 }

    const filteredItems = useMemo(() => {
        const q = kw.trim().toLowerCase();
        if (!q) return dictItems || [];
        return (dictItems || []).filter((d) =>
            `${d.l1_name || ''} ${d.l2_name || ''} ${d.l3_name || ''}`.toLowerCase().includes(q),
        );
    }, [dictItems, kw]);

    // 将扁平词条按 一级 → 二级 → 三级 聚合成默认全部展开的三级树
    const treeGroups = useMemo(() => {
        const l1Map = new Map();
        for (const item of filteredItems) {
            const l1 = String(item.l1_name || '').trim();
            const l2 = String(item.l2_name || '').trim();
            const l3 = String(item.l3_name || '').trim();
            if (!l1 || !l2) continue;
            if (!l1Map.has(l1)) {
                l1Map.set(l1, { l1, sortNo: item.sort_no ?? 100, l2Map: new Map(), itemCount: 0 });
            }
            const g1 = l1Map.get(l1);
            g1.itemCount += 1;
            if (!g1.l2Map.has(l2)) {
                g1.l2Map.set(l2, { l2, sortNo: item.sort_no ?? 100, items: [] });
            }
            g1.l2Map.get(l2).items.push({ ...item, l3_name: l3 });
        }
        return [...l1Map.values()].map((g1) => ({
            l1: g1.l1,
            sortNo: g1.sortNo,
            itemCount: g1.itemCount,
            l2List: [...g1.l2Map.values()],
        }));
    }, [filteredItems]);

    const treePag = usePagination(treeGroups, {
        defaultPageSize: 15,
        pageSizeOptions: [15, 30, 50],
        resetKey: kw,
    });

    const openCreateModal = ({ l1 = '', l2 = '', lockL1 = false, lockL2 = false } = {}) => {
        setModalState({
            mode: 'create',
            l1,
            l2,
            l3: '',
            sortNo: '100',
            lockL1,
            lockL2,
        });
    };

    const openEditItem = (item) => {
        setModalState({
            mode: 'edit_item',
            id: item.id,
            l1: item.l1_name || '',
            l2: item.l2_name || '',
            l3: item.l3_name || '',
            sortNo: String(item.sort_no ?? 100),
        });
    };

    const openRenameL1 = (l1) => {
        setModalState({ mode: 'rename_l1', oldL1: l1, newL1: l1 });
    };

    const openRenameL2 = (l1, l2) => {
        setModalState({ mode: 'rename_l2', l1, oldL2: l2, newL2: l2 });
    };

    const handleModalSubmit = async () => {
        if (!modalState) return;
        setBusy(true);
        try {
            if (modalState.mode === 'create') {
                const l1 = modalState.l1.trim();
                const l2 = modalState.l2.trim();
                const l3 = modalState.l3.trim();
                if (!l1 || !l2) {
                    toast?.('一级分类与二级分类均不能为空', 'danger');
                    setBusy(false);
                    return;
                }
                if (modalState.lockL2 && !l3) {
                    toast?.('请输入要新增的三级分类名称', 'danger');
                    setBusy(false);
                    return;
                }
                await supApi('/dict', {
                    method: 'POST',
                    body: {
                        l1_name: l1,
                        l2_name: l2,
                        l3_name: l3,
                        sort_no:
                            modalState.sortNo !== '' && Number.isFinite(Number(modalState.sortNo))
                                ? Number(modalState.sortNo)
                                : 100,
                    },
                });
                toast?.('已新增分类节点');
            } else if (modalState.mode === 'edit_item') {
                const l1 = modalState.l1.trim();
                const l2 = modalState.l2.trim();
                const l3 = modalState.l3.trim();
                if (!l1 || !l2) {
                    toast?.('一级分类与二级分类均不能为空', 'danger');
                    setBusy(false);
                    return;
                }
                await supApi(`/dict/${modalState.id}`, {
                    method: 'PATCH',
                    body: {
                        l1_name: l1,
                        l2_name: l2,
                        l3_name: l3,
                        sort_no:
                            modalState.sortNo !== '' && Number.isFinite(Number(modalState.sortNo))
                                ? Number(modalState.sortNo)
                                : 100,
                    },
                });
                toast?.('已更新分类词条');
            } else if (modalState.mode === 'rename_l1') {
                const newL1 = modalState.newL1.trim();
                if (!newL1) {
                    toast?.('一级分类名称不能为空', 'danger');
                    setBusy(false);
                    return;
                }
                await supApi('/dict/node', {
                    method: 'PATCH',
                    body: { level: 'l1', old_l1: modalState.oldL1, new_l1: newL1 },
                });
                toast?.(`已将一级分类「${modalState.oldL1}」更名为「${newL1}」`);
            } else if (modalState.mode === 'rename_l2') {
                const newL2 = modalState.newL2.trim();
                if (!newL2) {
                    toast?.('二级分类名称不能为空', 'danger');
                    setBusy(false);
                    return;
                }
                await supApi('/dict/node', {
                    method: 'PATCH',
                    body: { level: 'l2', l1_name: modalState.l1, old_l2: modalState.oldL2, new_l2: newL2 },
                });
                toast?.(`已将二级分类「${modalState.oldL2}」更名为「${newL2}」`);
            }
            setModalState(null);
            await reload();
        } catch (err) {
            toast?.(err.message || '保存分类失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const handleDeleteItem = async (item) => {
        const label = [item.l1_name, item.l2_name, item.l3_name].filter(Boolean).join(' / ');
        if (confirm) {
            const ok = await confirm({
                title: `确认删除分类「${label}」？`,
                body: '删除后仅影响后续新建与纪要自动归类联想，不影响已有任务历史记录。',
                confirmText: '确认删除',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setBusy(true);
        try {
            await supApi(`/dict/${item.id}`, { method: 'DELETE' });
            toast?.('已删除分类词条');
            await reload();
        } catch (err) {
            toast?.(err.message || '删除分类失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const handleDeleteNode = async (level, l1, l2 = '') => {
        const label = level === 'l1' ? `一级分类「${l1}」及其下属全部二、三级分类` : `二级分类「${l1} / ${l2}」及其下属全部三级分类`;
        if (confirm) {
            const ok = await confirm({
                title: `确认删除${label}？`,
                body: '删除后将移除该节点下的全部标准词条，不影响已有任务历史记录。',
                confirmText: '确认删除',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setBusy(true);
        try {
            const res = await supApi('/dict/node', {
                method: 'DELETE',
                body: { level, l1_name: l1, l2_name: l2 },
            });
            toast?.(`已删除 ${res?.deleted_count || 1} 条分类词条`);
            await reload();
        } catch (err) {
            toast?.(err.message || '删除节点失败', 'danger');
        } finally {
            setBusy(false);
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
            setImportOpen(false);
            await reload();
        } catch (err) {
            toast?.(err.message || '导入词库失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const modalTitle =
        modalState?.mode === 'rename_l1'
            ? '重命名一级分类'
            : modalState?.mode === 'rename_l2'
              ? `重命名二级分类 · ${modalState.l1}`
              : modalState?.mode === 'edit_item'
                ? '编辑分类词条'
                : modalState?.lockL2
                  ? `新增三级分类 · ${modalState.l1} / ${modalState.l2}`
                  : modalState?.lockL1
                    ? `新增二级分类 · ${modalState.l1}`
                    : '新增一、二、三级分类';

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 16 }} data-testid="sup-dict-admin">
            <div className="sup-subhead">
                <div className="sup-title-with-help">
                    <div className="q-section-title">业务分类（一级 / 二级 / 三级直接展开维护）</div>
                    <HelpTip text="按一级 → 二级 → 三级层级直接展开展示，各级均可直接新增、重命名或删除；供新建任务级联选择与纪要智能抽取自动归类使用。" />
                </div>
                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="download"
                        onClick={() => window.open(buildSupDownloadUrl('/dict/template'), '_blank', 'noopener')}
                    >
                        下载模板
                    </Button>
                    <Button
                        size="sm"
                        variant="secondary"
                        icon="upload"
                        onClick={() => setImportOpen(true)}
                        data-testid="sup-dict-import-btn"
                    >
                        批量导入
                    </Button>
                    <Button
                        size="sm"
                        variant="primary"
                        icon="plus"
                        onClick={() => openCreateModal()}
                        data-testid="sup-dict-add-btn"
                    >
                        新增分类
                    </Button>
                </div>
            </div>

            <div className="sup-toolbar" style={{ justifyContent: 'space-between' }}>
                <SearchInput
                    value={kw}
                    onChange={setKw}
                    placeholder="搜索一级、二级或三级分类名称…"
                    className="sup-search"
                    data-testid="sup-dict-search"
                />
                <span className="q-subtle q-mono">
                    {`共 ${treeGroups.length} 个一级分类 · ${filteredItems.length} 条记录`}
                </span>
            </div>

            {treeGroups.length === 0 ? (
                <EmptyState
                    icon="inbox"
                    title={kw ? '未找到匹配的业务分类' : '暂无业务分类词条'}
                    desc={kw ? '请调整搜索词后重试。' : '点击右上角「新增分类」或「批量导入」维护一、二、三级标准业务分类。'}
                />
            ) : (
                <div className="sup-dict-tree" data-testid="sup-dict-tree">
                    {treePag.pageItems.map((g1, gIdx) => (
                        <section
                            key={g1.l1}
                            className="sup-dict-l1-card sup-stagger-item"
                            style={{ '--sup-i': gIdx }}
                            data-testid={`sup-dict-l1-${gIdx}`}
                        >
                            <div className="sup-dict-l1-head">
                                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
                                    <Tag tone="brand">一级</Tag>
                                    <span className="sup-dict-l1-title">{g1.l1}</span>
                                    <span className="q-subtle q-mono">{`${g1.l2List.length} 个二级`}</span>
                                </div>
                                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                                    <Button
                                        size="sm"
                                        variant="ghost"
                                        icon="plus"
                                        disabled={busy}
                                        onClick={() => openCreateModal({ l1: g1.l1, lockL1: true })}
                                        data-testid={`sup-dict-add-l2-${gIdx}`}
                                    >
                                        新增二级
                                    </Button>
                                    <IconButton
                                        icon="pencil"
                                        label={`重命名一级分类 ${g1.l1}`}
                                        size="sm"
                                        disabled={busy}
                                        onClick={() => openRenameL1(g1.l1)}
                                    />
                                    <IconButton
                                        icon="trash"
                                        label={`删除一级分类 ${g1.l1}`}
                                        size="sm"
                                        disabled={busy}
                                        onClick={() => handleDeleteNode('l1', g1.l1)}
                                    />
                                </div>
                            </div>

                            <div className="sup-dict-l2-list">
                                {g1.l2List.map((g2, l2Idx) => {
                                    const l3Entries = g2.items.filter((it) => Boolean(it.l3_name));
                                    return (
                                        <div
                                            key={`${g1.l1}::${g2.l2}`}
                                            className="sup-dict-l2-row"
                                            data-testid={`sup-dict-l2-${gIdx}-${l2Idx}`}
                                        >
                                            <div className="sup-dict-l2-head">
                                                <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
                                                    <Tag>二级</Tag>
                                                    <span className="sup-dict-l2-title">{g2.l2}</span>
                                                </div>
                                                <div style={{ display: 'inline-flex', alignItems: 'center', gap: 4 }}>
                                                    <Button
                                                        size="sm"
                                                        variant="ghost"
                                                        icon="plus"
                                                        disabled={busy}
                                                        onClick={() =>
                                                            openCreateModal({
                                                                l1: g1.l1,
                                                                l2: g2.l2,
                                                                lockL1: true,
                                                                lockL2: true,
                                                            })
                                                        }
                                                    >
                                                        新增三级
                                                    </Button>
                                                    <IconButton
                                                        icon="pencil"
                                                        label={`重命名二级分类 ${g2.l2}`}
                                                        size="sm"
                                                        disabled={busy}
                                                        onClick={() => openRenameL2(g1.l1, g2.l2)}
                                                    />
                                                    <IconButton
                                                        icon="trash"
                                                        label={`删除二级分类 ${g2.l2}`}
                                                        size="sm"
                                                        disabled={busy}
                                                        onClick={() => handleDeleteNode('l2', g1.l1, g2.l2)}
                                                    />
                                                </div>
                                            </div>

                                            <div className="sup-dict-l3-list">
                                                <span className="sup-dict-l3-label">三级：</span>
                                                {l3Entries.length > 0 ? (
                                                    l3Entries.map((item) => (
                                                        <span key={item.id} className="sup-dict-l3-chip" data-testid={`sup-dict-l3-${item.id}`}>
                                                            <span>{item.l3_name}</span>
                                                            <IconButton
                                                                icon="pencil"
                                                                label={`编辑三级分类 ${item.l3_name}`}
                                                                size="sm"
                                                                disabled={busy}
                                                                onClick={() => openEditItem(item)}
                                                            />
                                                            <IconButton
                                                                icon="trash"
                                                                label={`删除三级分类 ${item.l3_name}`}
                                                                size="sm"
                                                                disabled={busy}
                                                                onClick={() => handleDeleteItem(item)}
                                                            />
                                                        </span>
                                                    ))
                                                ) : (
                                                    <span className="q-subtle">
                                                        暂未细分三级（可点右侧「新增三级」补充）
                                                    </span>
                                                )}
                                            </div>
                                        </div>
                                    );
                                })}
                            </div>
                        </section>
                    ))}
                </div>
            )}

            <Pagination
                total={treePag.total}
                page={treePag.page}
                pageSize={treePag.pageSize}
                pageSizeOptions={treePag.pageSizeOptions}
                unit="个一级分类"
                onPageChange={treePag.setPage}
                onPageSizeChange={treePag.setPageSize}
                testId="sup-dict-pagination"
            />

            <Modal
                open={Boolean(modalState)}
                size="s"
                title={modalTitle}
                onClose={() => !busy && setModalState(null)}
                testId="sup-dict-edit-modal"
                footer={
                    <>
                        <Button variant="ghost" disabled={busy} onClick={() => setModalState(null)}>
                            取消
                        </Button>
                        <Button
                            variant="primary"
                            busy={busy}
                            onClick={handleModalSubmit}
                            data-testid="sup-dict-edit-save"
                        >
                            保存
                        </Button>
                    </>
                }
            >
                {modalState?.mode === 'rename_l1' ? (
                    <Field label="一级分类名称" required>
                        <Input
                            value={modalState.newL1}
                            onChange={(e) => setModalState((p) => ({ ...p, newL1: e.target.value }))}
                            placeholder="输入新的一级分类名称"
                            data-testid="sup-dict-modal-l1"
                        />
                    </Field>
                ) : modalState?.mode === 'rename_l2' ? (
                    <Field label="二级分类名称" required>
                        <Input
                            value={modalState.newL2}
                            onChange={(e) => setModalState((p) => ({ ...p, newL2: e.target.value }))}
                            placeholder="输入新的二级分类名称"
                            data-testid="sup-dict-modal-l2"
                        />
                    </Field>
                ) : modalState ? (
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 12 }}>
                        <Field label="一级分类" required>
                            <Input
                                value={modalState.l1}
                                disabled={Boolean(modalState.lockL1)}
                                onChange={(e) => setModalState((p) => ({ ...p, l1: e.target.value }))}
                                placeholder="如：信息"
                                data-testid="sup-dict-modal-l1"
                            />
                        </Field>
                        <Field label="二级分类" required>
                            <Input
                                value={modalState.l2}
                                disabled={Boolean(modalState.lockL2)}
                                onChange={(e) => setModalState((p) => ({ ...p, l2: e.target.value }))}
                                placeholder="如：人工智能规模化应用"
                                data-testid="sup-dict-modal-l2"
                            />
                        </Field>
                        <Field label={modalState.lockL2 ? '三级分类' : '三级分类（可选）'} required={Boolean(modalState.lockL2)}>
                            <Input
                                value={modalState.l3}
                                onChange={(e) => setModalState((p) => ({ ...p, l3: e.target.value }))}
                                placeholder="如：智能运检"
                                data-testid="sup-dict-modal-l3"
                            />
                        </Field>
                        <Field label="排序号">
                            <NumberStepper
                                value={modalState.sortNo}
                                onChange={(v) => setModalState((p) => ({ ...p, sortNo: v }))}
                                step={10}
                                testId="sup-dict-sort-no"
                            />
                        </Field>
                    </div>
                ) : null}
            </Modal>

            <Modal
                open={importOpen}
                size="s"
                title="批量导入一、二、三级业务分类"
                onClose={() => !busy && setImportOpen(false)}
                testId="sup-dict-import-modal"
                footer={
                    <Button variant="ghost" disabled={busy} onClick={() => setImportOpen(false)}>
                        关闭
                    </Button>
                }
            >
                <FileDropzone
                    label={busy ? '正在导入分类词库…' : '拖拽或点击选择标准分类词库 Excel（.xlsx）'}
                    hint="列格式：一级分类 | 二级分类 | 三级分类（可选）| 排序号（可选）"
                    accept=".xlsx"
                    disabled={busy}
                    onFiles={handleImport}
                    testId="sup-dict-import-dropzone"
                />
            </Modal>
        </div>
    );
}
