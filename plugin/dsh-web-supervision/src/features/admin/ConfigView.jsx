// 督办规则配置视图：集中维护「任务类别 / 分类词库 / 报告模板（月报+周报）」
import React, { useState } from 'react';
import { Segmented } from '@dsh-web/ui';
import { CategoryConfigPanel } from './CategoryConfigPanel.jsx';
import { DictConfigPanel } from './DictConfigPanel.jsx';
import { TemplateSection } from '../mreport/TemplateSection.jsx';

export function ConfigView() {
    const [tab, setTab] = useState('categories');

    return (
        <div style={{ display: 'flex', flexDirection: 'column', gap: 20 }} data-testid="sup-view-body-config">
            <div>
                <Segmented
                    items={[
                        { value: 'categories', label: '任务类别', testId: 'sup-cfg-tab-categories' },
                        { value: 'dict', label: '分类词库', testId: 'sup-cfg-tab-dict' },
                        { value: 'templates', label: '报告模板', testId: 'sup-cfg-tab-templates' },
                    ]}
                    value={tab}
                    onChange={setTab}
                    testId="sup-config-tabs"
                />
            </div>

            {tab === 'categories' ? <CategoryConfigPanel /> : null}
            {tab === 'dict' ? <DictConfigPanel /> : null}
            {tab === 'templates' ? <TemplateSection canEdit /> : null}
        </div>
    );
}
