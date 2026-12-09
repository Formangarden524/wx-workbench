import { Layout, Tabs, Typography } from 'antd'
import { useState } from 'react'
import DmView from './pages/DmView'
import GroupView from './pages/GroupView'
import Insights from './pages/Insights'
import Overview from './pages/Overview'

export interface Selection {
  id: string
  type: 'group' | 'dm'
  name: string
}

export default function App() {
  const [tab, setTab] = useState('overview')
  const [selected, setSelected] = useState<Selection | null>(null)

  const openSession = (sel: Selection) => {
    setSelected(sel)
    setTab(sel.type === 'group' ? 'group' : 'dm')
  }

  return (
    <Layout style={{ minHeight: '100vh' }}>
      <Layout.Header style={{ display: 'flex', alignItems: 'center', gap: 16 }}>
        <Typography.Title level={3} style={{ color: '#fff', margin: 0, flex: 1 }}>
          微信聊天分析工作台
        </Typography.Title>
        <a href="/moments/" target="_blank" rel="noreferrer" style={{ color: '#91caff' }}>
          朋友圈备份 →
        </a>
      </Layout.Header>
      <Layout.Content style={{ padding: 16 }}>
        <Tabs
          activeKey={tab}
          onChange={setTab}
          items={[
            { key: 'overview', label: '总览', children: <Overview onOpen={openSession} /> },
            { key: 'group', label: '群聊分析', children: <GroupView selected={selected} /> },
            { key: 'dm', label: '私聊分析', children: <DmView selected={selected} /> },
            { key: 'insights', label: '深度洞察', children: <Insights /> },
          ]}
        />
      </Layout.Content>
    </Layout>
  )
}
