// 统一三层树形抽屉内容组件：【未办 / 已办】→【任务类别（仅周月会部署任务默认展开）】→【各部门中心（含类别/部门一键处理）】
import React, { useMemo, useState } from 'react';
import { Button, CheckControl, CollapseBox, CountBadge, EmptyState, Icon, Tag, useConfirm } from '@dsh-web/ui';

export function isDefaultExpandedCategory(catCode, catName) {
    const code = String(catCode || '').toUpperCase();
    const name = String(catName || '');
    return code === 'ZYH' || name.includes('周月会');
}

function buildCategoryDeptGroups(items = []) {
    const catMap = new Map();
    for (const item of items) {
        const catKey = String(item.categoryKey || item.category_id || item.category_name || 'other');
        const catCode = String(item.categoryCode || item.category_code || '');
        const catName = String(item.categoryName || item.category_name || '未分类事项');
        if (!catMap.has(catKey)) {
            catMap.set(catKey, {
                catKey,
                catCode,
                catName,
                defaultExpanded: isDefaultExpandedCategory(catCode, catName),
                deptMap: new Map(),
                totalCount: 0,
                batchSpecs: [],
                _batchSeen: new Set(),
            });
        }
        const cObj = catMap.get(catKey);
        cObj.totalCount += 1;

        const deptName = String(item.deptName || item.dept_name || item.resp_dept_label || '待分配归口').trim() || '待分配归口';
        const deptKey = String(item.deptKey || item.dept_id || deptName);
        if (!cObj.deptMap.has(deptKey)) {
            cObj.deptMap.set(deptKey, {
                deptKey,
                deptName,
                items: [],
                batchSpecs: [],
                _batchSeen: new Set(),
            });
        }
        const dObj = cObj.deptMap.get(deptKey);
        dObj.items.push(item);

        if (item.batchSpec && item.batchSpec.key) {
            if (!cObj._batchSeen.has(item.batchSpec.key)) {
                cObj._batchSeen.add(item.batchSpec.key);
                cObj.batchSpecs.push(item.batchSpec);
            }
            if (!dObj._batchSeen.has(item.batchSpec.key)) {
                dObj._batchSeen.add(item.batchSpec.key);
                dObj.batchSpecs.push(item.batchSpec);
            }
        }
    }

    const categories = [...catMap.values()].map((c) => ({
        catKey: c.catKey,
        catCode: c.catCode,
        catName: c.catName,
        defaultExpanded: c.defaultExpanded,
        totalCount: c.totalCount,
        batchSpecs: c.batchSpecs,
        depts: [...c.deptMap.values()]
            .map((d) => ({
                deptKey: d.deptKey,
                deptName: d.deptName,
                items: d.items,
                batchSpecs: d.batchSpecs,
            }))
            .sort((a, b) => b.items.length - a.items.length || a.deptName.localeCompare(b.deptName, 'zh-CN')),
    }));

    categories.sort((a, b) => {
        if (a.defaultExpanded !== b.defaultExpanded) return a.defaultExpanded ? -1 : 1;
        return b.totalCount - a.totalCount || a.catName.localeCompare(b.catName, 'zh-CN');
    });

    return categories;
}

export function UnifiedTaskTree({
    sections = [], // [{ key: 'undone'|'done'|'all', label?: string, hideHeader?: boolean, items: [...] }]
    forceExpandAll = false,
    selectedBatchKeys = null,
    onToggleBatchKeys = null,
    onQuickBatchHandle = null,
    batchBusy = false,
    renderRow,
    emptyTitle = '当前暂无事项',
    emptyDesc = '可切换筛选条件或清除关键词查看其他事项。',
    testId = 'sup-unified-tree',
}) {
    const [toggleOverrides, setToggleOverrides] = useState({});
    const confirm = useConfirm();

    const triggerQuickBatch = async (specs, scopeName) => {
        if (!onQuickBatchHandle || !specs?.length) return;
        const stepCount = specs.filter((s) => s.kind === 'step').length;
        if (stepCount > 0 && confirm) {
            const ok = await confirm({
                title: `确认一键处理「${scopeName}」？`,
                body: `将批量审批通过 ${stepCount} 项待审节点${specs.length > stepCount ? `并签收 ${specs.length - stepCount} 项提醒` : ''}（审批意见默认「同意」）。`,
                confirmText: `确认处理（${specs.length}）`,
                cancelText: '取消',
            });
            if (!ok) return;
        }
        onQuickBatchHandle(specs, scopeName);
    };

    const builtSections = useMemo(() => {
        return (sections || [])
            .map((sec) => ({
                ...sec,
                categories: buildCategoryDeptGroups(sec.items || []),
            }))
            .filter((sec) => sec.categories.length > 0);
    }, [sections]);

    if (builtSections.length === 0) {
        return <EmptyState icon="checkCircle" title={emptyTitle} desc={emptyDesc} />;
    }

    const isCatExpanded = (fullKey, defaultExpanded) => {
        if (forceExpandAll) return true;
        if (Object.prototype.hasOwnProperty.call(toggleOverrides, fullKey)) {
            return Boolean(toggleOverrides[fullKey]);
        }
        return Boolean(defaultExpanded);
    };

    const toggleCat = (fullKey, curVal) => {
        setToggleOverrides((prev) => ({ ...prev, [fullKey]: !curVal }));
    };

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 14 }} data-testid={testId}>
            {builtSections.map((sec) => (
                <section key={sec.key} className="sup-tree-section" data-testid={`${testId}-l1-${sec.key}`}>
                    {!sec.hideHeader && sec.label ? (
                        <div className="sup-tree-l1-head">
                            <div style={{ display: 'flex', alignItems: 'center', gap: 8 }}>
                                <span>{sec.label}</span>
                                <CountBadge count={(sec.items || []).length} tone={sec.key === 'undone' ? 'warn' : undefined} />
                            </div>
                        </div>
                    ) : null}

                    {sec.categories.map((cat) => {
                        const fullKey = `${sec.key}::${cat.catKey}`;
                        const effectiveDefault = Boolean(
                            cat.defaultExpanded ||
                                sec.categories.length === 1 ||
                                (sec.items || []).length <= 5,
                        );
                        const expanded = isCatExpanded(fullKey, effectiveDefault);
                        const catKeys = cat.batchSpecs.map((s) => s.key);
                        const catAllChecked =
                            Boolean(selectedBatchKeys && catKeys.length > 0) &&
                            catKeys.every((k) => selectedBatchKeys.has(k));
                        const catSomeChecked =
                            Boolean(selectedBatchKeys && catKeys.length > 0) &&
                            catKeys.some((k) => selectedBatchKeys.has(k));

                        return (
                            <div
                                key={fullKey}
                                className="sup-tree-l2-card"
                                data-testid={`sup-tree-cat-${cat.catCode || cat.catKey}`}
                                data-expanded={expanded ? 'true' : 'false'}
                            >
                                <div
                                    className="sup-tree-l2-head"
                                    role="button"
                                    tabIndex={0}
                                    onClick={() => toggleCat(fullKey, expanded)}
                                    onKeyDown={(e) => {
                                        if (e.key === 'Enter' || e.key === ' ') {
                                            e.preventDefault();
                                            toggleCat(fullKey, expanded);
                                        }
                                    }}
                                >
                                    <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap', minWidth: 0 }}>
                                        {onToggleBatchKeys && catKeys.length > 0 ? (
                                            <span onClick={(e) => e.stopPropagation()}>
                                                <CheckControl
                                                    checked={catAllChecked}
                                                    indeterminate={catSomeChecked && !catAllChecked}
                                                    onChange={(val) => onToggleBatchKeys(catKeys, val)}
                                                    label={`勾选「${cat.catName}」全部可处理项`}
                                                />
                                            </span>
                                        ) : null}
                                        <span className="sup-chevron-rot" data-expanded={expanded ? 'true' : undefined}>
                                            <Icon name="chevronRight" size={15} />
                                        </span>
                                        <span style={{ fontWeight: 600 }}>{cat.catName}</span>
                                        <Tag>{`${cat.totalCount} 项 · ${cat.depts.length} 部门`}</Tag>
                                    </div>

                                    <div
                                        style={{ display: 'flex', alignItems: 'center', gap: 6, flexShrink: 0 }}
                                        onClick={(e) => e.stopPropagation()}
                                    >
                                        {onQuickBatchHandle && cat.depts.length > 1 && cat.batchSpecs.length > 1 ? (
                                            <Button
                                                size="sm"
                                                variant="secondary"
                                                busy={batchBusy}
                                                onClick={() => triggerQuickBatch(cat.batchSpecs, cat.catName)}
                                                data-testid={`sup-tree-cat-handle-${cat.catCode || cat.catKey}`}
                                            >
                                                {`一键处理所有部门（${cat.batchSpecs.length}）`}
                                            </Button>
                                        ) : null}
                                    </div>
                                </div>

                                <CollapseBox open={expanded}>
                                    <div className="sup-tree-l2-body">
                                        {cat.depts.map((dept) => {
                                            const deptKeys = dept.batchSpecs.map((s) => s.key);
                                            const deptAllChecked =
                                                Boolean(selectedBatchKeys && deptKeys.length > 0) &&
                                                deptKeys.every((k) => selectedBatchKeys.has(k));
                                            const deptSomeChecked =
                                                Boolean(selectedBatchKeys && deptKeys.length > 0) &&
                                                deptKeys.some((k) => selectedBatchKeys.has(k));

                                            return (
                                                <div
                                                    key={`${fullKey}::${dept.deptKey}`}
                                                    className="sup-tree-l3-box"
                                                    data-testid={`sup-tree-dept-${dept.deptKey}`}
                                                >
                                                    <div className="sup-tree-l3-head">
                                                        <div style={{ display: 'flex', alignItems: 'center', gap: 8, flexWrap: 'wrap' }}>
                                                            {onToggleBatchKeys && deptKeys.length > 0 ? (
                                                                <CheckControl
                                                                    checked={deptAllChecked}
                                                                    indeterminate={deptSomeChecked && !deptAllChecked}
                                                                    onChange={(val) => onToggleBatchKeys(deptKeys, val)}
                                                                    label={`勾选「${dept.deptName}」全部可处理项`}
                                                                />
                                                            ) : null}
                                                            <span>{dept.deptName}</span>
                                                            <span className="q-subtle">{`${dept.items.length} 项`}</span>
                                                        </div>
                                                        {onQuickBatchHandle && dept.batchSpecs.length > 1 ? (
                                                            <Button
                                                                size="sm"
                                                                variant="secondary"
                                                                busy={batchBusy}
                                                                onClick={() =>
                                                                    triggerQuickBatch(
                                                                        dept.batchSpecs,
                                                                        `${cat.catName} · ${dept.deptName}`,
                                                                    )
                                                                }
                                                                data-testid={`sup-tree-dept-handle-${dept.deptKey}`}
                                                            >
                                                                {`一键处理本部门（${dept.batchSpecs.length}）`}
                                                            </Button>
                                                        ) : null}
                                                    </div>
                                                    <div className="sup-flat-list" style={{ borderTop: 'none' }}>
                                                        {dept.items.map((item, idx) => renderRow(item, idx))}
                                                    </div>
                                                </div>
                                            );
                                        })}
                                    </div>
                                </CollapseBox>
                            </div>
                        );
                    })}
                </section>
            ))}
        </div>
    );
}
