// 第 5 顶栏「配置」视图（Decision A1：集中收纳任务类别、分类词库、月报模板）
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
                        { value: 'templates', label: '月报模板', testId: 'sup-cfg-tab-templates' },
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
