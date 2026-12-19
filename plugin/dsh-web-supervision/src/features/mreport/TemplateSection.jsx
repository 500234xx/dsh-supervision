// 月报公文模板配置（纯月报：支持公文 Word 母版 .docx 规则嗅探与 AI 识别、正文章节与主办附表完整增删改）
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    EmptyState,
    Field,
    FileDropzone,
    HelpTip,
    IconButton,
    Input,
    Modal,
    StatusDot,
    Switch,
    TableSkeleton,
    Tag,
    useConfirm,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { readFilesAsAttachments } from '../../lib/helpers.js';
import { EditableListTable } from '../../shared/EditableListTable.jsx';

const CN_NUMS = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
const MONTHLY_SECTIONS = ['上月工作开展情况', '本月工作计划', '工作提醒', '存在问题及建议'];

function formatCnSectionNo(idx) {
    return `${CN_NUMS[idx] || idx + 1}、`;
}

function defaultMonthlyTables() {
    return [
        {
            name: '附表1 · 年度重点工作开展情况表',
            table_kind: 'annual',
            role_kind: 'resp',
            layout: 'official_5col',
            columns: ['Ⅰ级分类', 'Ⅱ级分类', '任务内容', '牵头部门（中心）', '工作进展'],
        },
        {
            name: '附表2 · 本月重点督办及在办例会任务进展表',
            table_kind: 'meeting',
            role_kind: 'resp',
            layout: 'official_5col',
            columns: ['Ⅰ级分类', 'Ⅱ级分类', '任务内容', '牵头部门（中心）', '工作进展'],
        },
    ];
}

function applyParsedDocxResult(prev, res) {
    if (!prev) return prev;
    const body = res?.parsed && typeof res.parsed === 'object' ? res.parsed : res || {};
    const rawSecs = Array.isArray(body.sections) ? body.sections : [];
    const cleanedSecs = rawSecs
        .map((s) =>
            String(s || '')
                .replace(/^[一二三四五六七八九十\d]+[、.．]\s*/, '')
                .trim(),
        )
        .filter(Boolean);

    const nextMarkers =
        body.markers && typeof body.markers === 'object'
            ? { ...body.markers }
            : { ...(prev.markers || {}) };

    for (const k of [
        'cover_title_prefix',
        'department_placeholder_keywords',
        'notes_prefixes',
        'appendix_anchors',
        'section_bodies',
        'has_task_table',
        'sample_sections',
    ]) {
        if (body[k] !== undefined && nextMarkers[k] === undefined) {
            nextMarkers[k] = body[k];
        }
    }
    if (rawSecs.length > 0) {
        nextMarkers.raw_sections = rawSecs;
    }

    return {
        ...prev,
        sections: cleanedSecs.length > 0 ? cleanedSecs : prev.sections,
        markers: nextMarkers,
    };
}

export function TemplateSection({ canEdit = true }) {
    const toast = useToast();
    const confirm = useConfirm();
    const [templates, setTemplates] = useState([]);
    const [loading, setLoading] = useState(true);
    const [editing, setEditing] = useState(null);
    const [busy, setBusy] = useState(false);
    const [parseRuleBusy, setParseRuleBusy] = useState(false);
    const [parseLlmBusy, setParseLlmBusy] = useState(false);
    const [rowBusyId, setRowBusyId] = useState(null);

    const load = useCallback(async () => {
        setLoading(true);
        try {
            const res = await supApi('/mreport/templates?period_type=monthly');
            setTemplates(res.templates || []);
        } catch (err) {
            toast?.(err.message || '加载月报模板失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [toast]);

    useEffect(() => {
        load();
    }, [load]);

    const monthlyTemplates = useMemo(
        () =>
            (templates || []).filter((tpl) => {
                const pt = tpl.period_type || tpl.config?.period_type || 'monthly';
                return pt === 'monthly';
            }),
        [templates],
    );

    const openCreate = () => {
        const tbs = defaultMonthlyTables();
        setEditing({
            id: null,
            period_type: 'monthly',
            name: '部门月度工作情况汇报模板',
            sections: [...MONTHLY_SECTIONS],
            tables: tbs.map((t) => ({ ...t, columns: [...(t.columns || [])] })),
            has_docx: false,
            docx_filename: '',
            docx_data: '',
            docx_action: 'keep',
            markers: {},
        });
    };

    const openEdit = (tpl) => {
        const secs = tpl.config?.sections || MONTHLY_SECTIONS;
        const rawTables = (tpl.config?.tables || defaultMonthlyTables()).filter(
            (t) => (t?.role_kind || 'resp') !== 'coop',
        );
        const tbs = (rawTables.length ? rawTables : defaultMonthlyTables()).map((t, idx) => ({
            name: t.name || '',
            table_kind: t.table_kind || (idx === 0 ? 'annual' : 'meeting'),
            role_kind: 'resp',
            layout: t.layout || 'official_5col',
            columns: [...(t.columns || [])],
        }));
        const hasDocx = Boolean(tpl.has_docx || tpl.docx_filename);
        setEditing({
            id: tpl.id,
            period_type: 'monthly',
            name: tpl.name || '',
            sections: secs.length ? [...secs] : [''],
            tables: tbs,
            has_docx: hasDocx,
            docx_filename: tpl.docx_filename || '',
            docx_data: '',
            docx_action: 'keep',
            markers: tpl.markers && typeof tpl.markers === 'object' ? { ...tpl.markers } : {},
        });
    };

    const handleUploadDocxFiles = async (files) => {
        const picked = files?.[0];
        if (!picked) return;
        setParseRuleBusy(true);
        try {
            const [att] = await readFilesAsAttachments([picked]);
            if (!att?.file_data) {
                throw new Error('未能读取所选 Word 母版文件内容');
            }
            setEditing((prev) =>
                prev
                    ? {
                          ...prev,
                          has_docx: true,
                          docx_filename: att.file_name,
                          docx_data: att.file_data,
                          docx_action: 'set',
                      }
                    : prev,
            );
            const res = await supApi('/mreport/templates/parse-docx', {
                method: 'POST',
                body: {
                    file_name: att.file_name,
                    file_data: att.file_data,
                    use_llm: false,
                },
            });
            setEditing((prev) => applyParsedDocxResult(prev, res));
            const foundSecs = Array.isArray(res?.sections) ? res.sections.length : 0;
            toast?.(
                foundSecs > 0
                    ? `已挂载母版「${att.file_name}」，自动识别 ${foundSecs} 个正文章节与版式锚点`
                    : `已挂载母版「${att.file_name}」并提取版式锚点`,
            );
        } catch (err) {
            toast?.(err.message || '解析 Word 母版失败，可手工核对章节配置', 'danger');
        } finally {
            setParseRuleBusy(false);
        }
    };

    const handleLlmParseDocx = async () => {
        if (!editing?.docx_data) return;
        setParseLlmBusy(true);
        try {
            const res = await supApi('/mreport/templates/parse-docx', {
                method: 'POST',
                body: {
                    file_name: editing.docx_filename || 'template.docx',
                    file_data: editing.docx_data,
                    use_llm: true,
                },
            });
            setEditing((prev) => applyParsedDocxResult(prev, res));
            const foundSecs = Array.isArray(res?.sections) ? res.sections.length : 0;
            toast?.(
                foundSecs > 0
                    ? `AI 智能识别完成，已更新 ${foundSecs} 个章节与公文锚点`
                    : 'AI 智能识别完成，已更新母版锚点',
            );
        } catch (err) {
            toast?.(err.message || 'AI 智能识别章节与锚点失败，已保留当前配置', 'danger');
        } finally {
            setParseLlmBusy(false);
        }
    };

    const handleRemoveDocx = () => {
        setEditing((prev) =>
            prev
                ? {
                      ...prev,
                      has_docx: false,
                      docx_filename: '',
                      docx_data: '',
                      docx_action: 'clear',
                      markers: {},
                  }
                : prev,
        );
    };

    const handleSave = async () => {
        if (!editing.name.trim()) {
            toast?.('模板名称不能为空', 'danger');
            return;
        }
        const sections = (editing.sections || [])
            .map((s) => String(s || '').trim())
            .filter(Boolean);
        if (sections.length === 0) {
            toast?.('请至少配置一个正文章节', 'danger');
            return;
        }
        const tables = editing.tables.map((t, idx) => ({
            name: t.name.trim(),
            table_kind: t.table_kind || (idx === 0 ? 'annual' : 'meeting'),
            role_kind: 'resp',
            layout: 'official_5col',
            columns: (t.columns || [])
                .map((c) => String(c || '').trim())
                .filter(Boolean),
        }));
        for (let i = 0; i < tables.length; i += 1) {
            const tb = tables[i];
            if (!tb.name) {
                toast?.(`请填写附表 ${i + 1} 名称`, 'danger');
                return;
            }
        }
        setBusy(true);
        try {
            const payload = {
                name: editing.name.trim(),
                period_type: 'monthly',
                markers: editing.markers || {},
                config: {
                    period_type: 'monthly',
                    sections,
                    tables,
                },
            };
            if (editing.docx_action === 'set') {
                payload.docx_filename = editing.docx_filename || 'template.docx';
                payload.docx_data = editing.docx_data || '';
            } else if (editing.docx_action === 'clear') {
                payload.docx_filename = '';
                payload.docx_data = '';
                payload.markers = {};
            }
            if (editing.id) {
                await supApi(`/mreport/templates/${editing.id}`, {
                    method: 'PUT',
                    body: payload,
                });
                toast?.('月报模板已更新');
            } else {
                await supApi('/mreport/templates', {
                    method: 'POST',
                    body: payload,
                });
                toast?.('已新建月报模板');
            }
            setEditing(null);
            await load();
        } catch (err) {
            toast?.(err.message || '保存模板失败', 'danger');
        } finally {
            setBusy(false);
        }
    };

    const handleToggleEnabled = async (tpl) => {
        if (rowBusyId) return;
        setRowBusyId(tpl.id);
        try {
            await supApi(`/mreport/templates/${tpl.id}`, {
                method: 'PUT',
                body: { enabled: !tpl.enabled },
            });
            await load();
        } catch (err) {
            toast?.(err.message || '更新状态失败', 'danger');
        } finally {
            setRowBusyId(null);
        }
    };

    const handleDelete = async (tpl) => {
        if (rowBusyId) return;
        if (confirm) {
            const ok = await confirm({
                title: `确认删除月报模板「${tpl.name}」？`,
                body: '若已被历史月报期次引用，系统将自动转为停用保留历史记录；未引用模板将直接删除。',
                confirmText: '确认删除',
                cancelText: '取消',
                tone: 'danger',
            });
            if (!ok) return;
        }
        setRowBusyId(tpl.id);
        try {
            const res = await supApi(`/mreport/templates/${tpl.id}`, { method: 'DELETE' });
            toast?.(res.disabled ? '该模板已被历史期次引用，已自动停用' : '已删除模板');
            await load();
        } catch (err) {
            toast?.(err.message || '删除模板失败', 'danger');
        } finally {
            setRowBusyId(null);
        }
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid="sup-mreport-templates">
            <div className="sup-subhead">
                <div className="sup-title-with-help">
                    <div className="q-section-title">月报公文模板配置</div>
                    <HelpTip text="定义月报四章正文标题、标准 7 列年度附表与 5 列例会附表名称及可选公文 Word 母版（挂载 .docx 后原位保留页眉页脚与公文字体行距）。" />
                </div>
                {canEdit ? (
                    <Button size="sm" variant="primary" icon="plus" onClick={openCreate} data-testid="sup-tpl-create-btn">
                        新建月报模板
                    </Button>
                ) : null}
            </div>

            {loading ? (
                <TableSkeleton rows={3} />
            ) : monthlyTemplates.length === 0 ? (
                <EmptyState
                    icon="fileText"
                    title="尚未自定义月报模板"
                    desc="发起部门月报时默认采用内置四章公文与两张主办附表结构，可点击右上角新建自定义模板。"
                />
            ) : (
                <div className="sup-flat-list">
                    {(() => {
                        const activeDefaultId = monthlyTemplates.find((x) => x.enabled !== false)?.id;
                        return monthlyTemplates.map((tpl, idx) => {
                            const hasDocx = Boolean(tpl.has_docx || tpl.docx_filename);
                            const isDefaultActive = tpl.id === activeDefaultId;
                            return (
                                <div
                                    key={tpl.id}
                                    className="sup-todo-row sup-stagger-item"
                                    style={{ '--sup-i': idx, cursor: 'default' }}
                                >
                                    <div style={{ minWidth: 0, flex: 1 }}>
                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                            <span className="q-cell-title">{tpl.name}</span>
                                            {isDefaultActive ? (
                                                <Tag tone="brand">当前生效默认模板</Tag>
                                            ) : null}
                                            {hasDocx ? (
                                                <Tag icon="fileText">
                                                    {`已挂载 Word 母版：${tpl.docx_filename || '公文母版.docx'}`}
                                                </Tag>
                                            ) : null}
                                        </div>
                                    <div className="q-cell-meta">
                                        <span className="sup-meta-seg">
                                            <StatusDot
                                                tone={tpl.enabled !== false ? 'active' : 'idle'}
                                                label={tpl.enabled !== false ? '启用中' : '已停用'}
                                            />
                                        </span>
                                        <span className="sup-meta-seg">章节：{(tpl.config?.sections || []).join(' / ')}</span>
                                    </div>
                                </div>
                                {canEdit ? (
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                        <Switch
                                            checked={tpl.enabled !== false}
                                            disabled={rowBusyId === tpl.id}
                                            onChange={() => handleToggleEnabled(tpl)}
                                            label="启用模板"
                                        />
                                        <Button size="sm" variant="ghost" disabled={rowBusyId === tpl.id} onClick={() => openEdit(tpl)}>
                                            编辑
                                        </Button>
                                        <IconButton
                                            icon="trash"
                                            label="删除模板"
                                            size="sm"
                                            disabled={rowBusyId === tpl.id}
                                            onClick={() => handleDelete(tpl)}
                                        />
                                    </div>
                                ) : null}
                            </div>
                        );
                        });
                    })()}
                </div>
            )}

            {editing ? (
                <Modal
                    open
                    size="l"
                    title={editing.id ? '编辑月报模板' : '新建月报模板'}
                    onClose={() => !(busy || parseRuleBusy || parseLlmBusy) && setEditing(null)}
                    footer={
                        <>
                            <Button
                                variant="ghost"
                                disabled={busy || parseRuleBusy || parseLlmBusy}
                                onClick={() => setEditing(null)}
                            >
                                取消
                            </Button>
                            <Button
                                variant="primary"
                                busy={busy}
                                disabled={parseRuleBusy || parseLlmBusy}
                                onClick={handleSave}
                                data-testid="sup-tpl-save-btn"
                            >
                                保存模板
                            </Button>
                        </>
                    }
                >
                    <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }}>
                        <Field label="模板名称" required>
                            <Input
                                value={editing.name}
                                onChange={(e) => setEditing((p) => ({ ...p, name: e.target.value }))}
                            />
                        </Field>

                        <Field
                            label="公文 Word 母版（.docx 可选）"
                            helpTip="上传单位标准公文 .docx 母版后，导出部门汇报时将原位保留母版页眉、奇偶页页脚页码与公文样式；不上传则使用内置标准公文版式。"
                        >
                            <div className="sup-mr-tpl-docx-box" data-testid="sup-tpl-docx-section">
                                <FileDropzone
                                    accept=".docx"
                                    disabled={parseRuleBusy || parseLlmBusy || busy}
                                    label={
                                        parseRuleBusy
                                            ? '正在嗅探公文母版章节与版式锚点…'
                                            : editing.has_docx || editing.docx_filename
                                              ? `已挂载母版：${editing.docx_filename || '公文母版.docx'}（点击或拖拽更换）`
                                              : '拖拽或选择单位标准公文 Word 母版（.docx）'
                                    }
                                    hint="原位保留页眉、页脚页码与四级公文字体行距，自动剥离填表说明"
                                    onFiles={handleUploadDocxFiles}
                                    testId="sup-tpl-docx-dropzone"
                                />
                                <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: 10, flexWrap: 'wrap' }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                        {editing.has_docx || editing.docx_filename ? (
                                            <Tag icon="fileText">
                                                {`已挂载 Word 母版：${editing.docx_filename || '公文母版.docx'}`}
                                            </Tag>
                                        ) : (
                                            <span className="q-subtle">当前使用内置标准公文版式（未挂载外部 .docx 母版）</span>
                                        )}
                                        {editing.markers?.cover_title_prefix ? (
                                            <Tag>{`标题锚点：${editing.markers.cover_title_prefix}`}</Tag>
                                        ) : null}
                                        {editing.markers?.has_task_table ? (
                                            <Tag>含主办附表占位</Tag>
                                        ) : null}
                                    </div>

                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                        <Button
                                            type="button"
                                            size="sm"
                                            variant="secondary"
                                            icon="spark"
                                            busy={parseLlmBusy}
                                            disabled={!editing.docx_data || parseRuleBusy || busy}
                                            title={editing.docx_data ? '调用大模型细粒度识别正文章节与公文锚点' : '请先上传或重新选择 Word 母版文件后使用 AI 智能识别'}
                                            onClick={handleLlmParseDocx}
                                            data-testid="sup-tpl-llm-parse-btn"
                                        >
                                            {editing.docx_data ? 'AI 智能识别章节与锚点' : 'AI 识别（上传新母版后可用）'}
                                        </Button>
                                        {editing.has_docx || editing.docx_filename || editing.docx_data ? (
                                            <Button
                                                type="button"
                                                size="sm"
                                                variant="ghost"
                                                icon="trash"
                                                disabled={parseRuleBusy || parseLlmBusy || busy}
                                                onClick={handleRemoveDocx}
                                                data-testid="sup-tpl-remove-docx-btn"
                                            >
                                                移除母版
                                            </Button>
                                        ) : null}
                                    </div>
                                </div>
                            </div>
                        </Field>

                        <Field
                            label="正文章节"
                            helpTip="按公文结构顺序维护章节标题，系统自动前置「一、二、三…」编号。"
                            required
                        >
                            <EditableListTable
                                items={editing.sections || []}
                                onChange={(nextSections) => setEditing((p) => ({ ...p, sections: nextSections }))}
                                prefixHeader="序号"
                                valueHeader="章节标题"
                                getPrefix={formatCnSectionNo}
                                placeholder="请输入正文章节标题"
                                addLabel="添加章节"
                                testId="sup-tpl-sections-table"
                            />
                        </Field>
                        {editing.tables.map((tb, idx) => {
                            const isAnnualTb = tb.table_kind === 'annual' || idx === 0;
                            const fixedCols = isAnnualTb
                                ? '序号 · 工作任务 · 分项指标 · 工作要求 · 完成标准 · 牵头部门（中心） · 工作进展（7 列标准结构，自动合并前两列）'
                                : '序号 · 工作任务 · 完成标准 · 牵头部门（中心） · 工作进展（5 列标准结构）';
                            return (
                                <div key={tb.table_kind || idx} className="sup-branch-card">
                                    <Field label={`附表 ${idx + 1} 名称（本部门主办任务）`} required>
                                        <Input
                                            value={tb.name}
                                            onChange={(e) => {
                                                const next = [...editing.tables];
                                                next[idx] = { ...next[idx], name: e.target.value };
                                                setEditing((p) => ({ ...p, tables: next }));
                                            }}
                                        />
                                    </Field>
                                    <div className="q-subtle" style={{ fontSize: 'var(--q-fs-caption)' }}>
                                        {`固定导出列结构：${fixedCols}`}
                                    </div>
                                </div>
                            );
                        })}
                    </div>
                </Modal>
            ) : null}
        </div>
    );
}
