// 周月报双周期公文模板配置：支持「月报模板 | 周报模板」切换、公文 Word 母版（.docx）上传规则嗅探与 AI 智能识别章节锚点
import React, { useCallback, useEffect, useMemo, useState } from 'react';
import {
    Button,
    Combobox,
    EmptyState,
    Field,
    FileDropzone,
    HelpTip,
    IconButton,
    Input,
    Modal,
    Segmented,
    StatusDot,
    Switch,
    TableSkeleton,
    Tag,
    useToast,
} from '@dsh-web/ui';
import { supApi } from '../../app/api.js';
import { readFilesAsAttachments } from '../../lib/helpers.js';
import { EditableListTable } from '../../shared/EditableListTable.jsx';

const CN_NUMS = ['一', '二', '三', '四', '五', '六', '七', '八', '九', '十'];
const MONTHLY_SECTIONS = ['上月工作开展情况', '本月工作计划', '工作提醒', '存在问题及建议'];
const WEEKLY_SECTIONS = ['本周工作开展情况', '下周工作计划', '工作提醒', '存在问题及建议'];

function formatCnSectionNo(idx) {
    return `${CN_NUMS[idx] || idx + 1}、`;
}

function defaultTablesFor(periodType) {
    return [
        {
            name: periodType === 'weekly' ? '重点工作开展情况表' : '年度重点工作开展情况表',
            role_kind: 'resp',
            layout: 'official_5col',
            columns: ['Ⅰ级分类', 'Ⅱ级分类', '具体事项', '牵头部门（中心）', '工作进展'],
        },
        {
            name: '配合重点工作开展情况表',
            role_kind: 'coop',
            layout: 'official_5col',
            columns: ['Ⅰ级分类', 'Ⅱ级分类', '具体事项', '牵头部门（中心）', '工作进展'],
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
    const [periodType, setPeriodType] = useState('monthly'); // 'monthly' | 'weekly'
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
            const res = await supApi(`/mreport/templates?period_type=${encodeURIComponent(periodType)}`);
            setTemplates(res.templates || []);
        } catch (err) {
            toast?.(err.message || '加载报告模板失败', 'danger');
        } finally {
            setLoading(false);
        }
    }, [periodType, toast]);

    useEffect(() => {
        load();
    }, [load]);

    const filteredTemplates = useMemo(
        () =>
            (templates || []).filter((tpl) => {
                const pt = tpl.period_type || tpl.config?.period_type || 'monthly';
                return pt === periodType;
            }),
        [templates, periodType],
    );

    const openCreate = () => {
        const secs = periodType === 'weekly' ? WEEKLY_SECTIONS : MONTHLY_SECTIONS;
        const tbs = defaultTablesFor(periodType);
        setEditing({
            id: null,
            period_type: periodType,
            name: periodType === 'weekly' ? '部门周度工作情况汇报模板' : '部门月度工作情况汇报模板',
            sections: [...secs],
            tables: tbs.map((t) => ({ ...t, columns: [...(t.columns || [])] })),
            has_docx: false,
            docx_filename: '',
            docx_data: '',
            docx_action: 'keep',
            markers: {},
        });
    };

    const openEdit = (tpl) => {
        const pt = tpl.period_type || tpl.config?.period_type || periodType;
        const fallbackSecs = pt === 'weekly' ? WEEKLY_SECTIONS : MONTHLY_SECTIONS;
        const secs = tpl.config?.sections || fallbackSecs;
        const tbs = (tpl.config?.tables || defaultTablesFor(pt)).map((t) => ({
            name: t.name || '',
            role_kind: t.role_kind || 'resp',
            layout: t.layout || 'official_5col',
            columns: [...(t.columns || [])],
        }));
        const hasDocx = Boolean(tpl.has_docx || tpl.docx_filename);
        setEditing({
            id: tpl.id,
            period_type: pt,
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
        const tables = editing.tables.map((t) => ({
            name: t.name.trim(),
            role_kind: t.role_kind,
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
            if (tb.columns.length === 0) {
                toast?.(`请为「${tb.name}」至少配置 1 个列头`, 'danger');
                return;
            }
            if (tb.columns.length > 6) {
                toast?.(`「${tb.name}」最多支持 6 列（当前 ${tb.columns.length} 列）`, 'danger');
                return;
            }
        }
        setBusy(true);
        try {
            const payload = {
                name: editing.name.trim(),
                period_type: editing.period_type,
                markers: editing.markers || {},
                config: {
                    period_type: editing.period_type,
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
                toast?.('报告模板已更新');
            } else {
                await supApi('/mreport/templates', {
                    method: 'POST',
                    body: payload,
                });
                toast?.('已新建报告模板');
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
                    <Segmented
                        items={[
                            { value: 'monthly', label: '月报模板', testId: 'sup-tpl-monthly' },
                            { value: 'weekly', label: '周报模板', testId: 'sup-tpl-weekly' },
                        ]}
                        value={periodType}
                        onChange={setPeriodType}
                        testId="sup-tpl-period-type"
                    />
                    <HelpTip text="定义四章公文正文标题、标准五列合并附表及可选公文 Word 母版（挂载 .docx 母版后自动套打原文件页眉页脚与四级公文字体行距）。" />
                </div>
                {canEdit ? (
                    <Button size="sm" variant="primary" icon="plus" onClick={openCreate}>
                        {`新建${periodType === 'weekly' ? '周报' : '月报'}模板`}
                    </Button>
                ) : null}
            </div>

            {loading ? (
                <TableSkeleton rows={3} />
            ) : filteredTemplates.length === 0 ? (
                <EmptyState
                    icon="fileText"
                    title={`尚未自定义${periodType === 'weekly' ? '周报' : '月报'}模板`}
                    desc={`系统在自动生成本期${periodType === 'weekly' ? '周报' : '月报'}时默认采用标准公文四章正文与五列合并附表。`}
                />
            ) : (
                <div className="sup-flat-list">
                    {filteredTemplates.map((tpl, idx) => {
                        const hasDocx = Boolean(tpl.has_docx || tpl.docx_filename);
                        return (
                            <div
                                key={tpl.id}
                                className="sup-todo-row sup-stagger-item"
                                style={{ '--sup-i': idx, cursor: 'default' }}
                            >
                                <div style={{ minWidth: 0, flex: 1 }}>
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                        <span className="q-cell-title">{tpl.name}</span>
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
                    })}
                </div>
            )}

            {editing ? (
                <Modal
                    open
                    size="l"
                    title={
                        editing.id
                            ? `编辑${editing.period_type === 'weekly' ? '周报' : '月报'}模板`
                            : `新建${editing.period_type === 'weekly' ? '周报' : '月报'}模板`
                    }
                    onClose={() => setEditing(null)}
                    footer={
                        <>
                            <Button variant="ghost" onClick={() => setEditing(null)}>取消</Button>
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
                        <div className="sup-kv-grid">
                            <Field label="模板名称" required>
                                <Input
                                    value={editing.name}
                                    onChange={(e) => setEditing((p) => ({ ...p, name: e.target.value }))}
                                />
                            </Field>
                            <Field label="适用汇报周期">
                                <Combobox
                                    value={editing.period_type}
                                    onChange={(v) => setEditing((p) => ({ ...p, period_type: v }))}
                                    options={[
                                        { value: 'monthly', label: '月度工作情况汇报（月报）' },
                                        { value: 'weekly', label: '周度工作情况汇报（周报）' },
                                    ]}
                                />
                            </Field>
                        </div>

                        <Field
                            label="公文 Word 母版（.docx 可选）"
                            helpTip="上传单位标准公文 .docx 母版后，导出部门汇报时将原位保留母版页眉、奇偶页页脚页码与公文样式，自动剥离「备注：」填表说明并守护正文竖版至附表横版分节；不上传则使用内置标准公文版式。"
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
                                            <Tag>含五列附表占位</Tag>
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
                                            onClick={handleLlmParseDocx}
                                            data-testid="sup-tpl-llm-parse-btn"
                                        >
                                            AI 智能识别章节与锚点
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
                        {editing.tables.map((tb, idx) => (
                            <div key={idx} className="sup-branch-card">
                                <div className="sup-kv-grid">
                                    <Field label={`附表 ${idx + 1} 名称`} required>
                                        <Input
                                            value={tb.name}
                                            onChange={(e) => {
                                                const next = [...editing.tables];
                                                next[idx] = { ...next[idx], name: e.target.value };
                                                setEditing((p) => ({ ...p, tables: next }));
                                            }}
                                        />
                                    </Field>
                                    <Field label="数据归集角色">
                                        <Combobox
                                            value={tb.role_kind}
                                            onChange={(v) => {
                                                const next = [...editing.tables];
                                                next[idx] = { ...next[idx], role_kind: v };
                                                setEditing((p) => ({ ...p, tables: next }));
                                            }}
                                            options={[
                                                { value: 'resp', label: '本部门主办重点任务' },
                                                { value: 'coop', label: '本部门配合协同任务' },
                                            ]}
                                        />
                                    </Field>
                                </div>
                                <Field
                                    label="列头配置"
                                    helpTip="标准公文采用五列合并版式（最多 6 列），前 3 列按业务分类与具体事项自动纵向/横向合并。"
                                    required
                                >
                                    <EditableListTable
                                        items={tb.columns || []}
                                        onChange={(nextCols) => {
                                            const next = [...editing.tables];
                                            next[idx] = { ...next[idx], columns: nextCols };
                                            setEditing((p) => ({ ...p, tables: next }));
                                        }}
                                        prefixHeader="列序"
                                        valueHeader="列头名称"
                                        getPrefix={(cIdx) => `第 ${cIdx + 1} 列`}
                                        placeholder="请输入列头名称"
                                        addLabel="添加列头"
                                        maxItems={6}
                                        testId={`sup-tpl-cols-table-${idx}`}
                                    />
                                </Field>
                            </div>
                        ))}
                    </div>
                </Modal>
            ) : null}
        </div>
    );
}
