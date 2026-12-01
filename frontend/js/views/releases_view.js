const BGReleasesView = {
  props: ["refreshKey"],
  data() {
    return { summary: null, rows: [], error: '', note: '', filter: '' };
  },
  computed: {
    filtered() {
      if (!this.filter) return this.rows;
      const f = this.filter.toLowerCase();
      return this.rows.filter(r => JSON.stringify(r).toLowerCase().includes(f));
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>原链释放</h2>
        <p class="hint">跨链桥铸赎守卫 · 原链释放视图</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>
      
      <details class="help-block">
        <summary>守卫台说明 · 原链释放</summary>
        <p>本页用于观测跨链铸赎守卫台中的原链释放数据。正式铸造凭证须先封存见证；赎回册回写须已开挑战期锁；原链释放在挑战满期且赎回册入账后方可执行。</p>
        <p>锁额只读口径：释后仍只读，禁止释后改额。释放须复核锁定正式金额与正式凭证金额一致，异额即账实漂移，整笔拒放。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>写路径互斥：正式拒写 vs 影子升正（须择一）</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <table class="data-table" v-if="filtered.length">
        <thead><tr><th>ID</th><th>释放号</th><th>意图</th><th>状态</th><th>执行人</th></tr></thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.id">
            <td>{{ r.id }}</td>
            <td class="mono">{{ r.release_code }}</td>
            <td>#{{ r.intent_id }}</td>
            <td><span class="badge">{{ r.status }}</span></td>
            <td>{{ r.released_by || '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无记录</p>
      <p class="hint">释放执行口对已只读锁额复核：正式凭证金额须等于锁定正式金额；只读戳随释放写回锁额正式栏。</p>
    </section>
  `,
      data() { return { rows: [], error: '', note: '' }; },
      async mounted() { await this.reload(); },
      watch: { refreshKey() { this.reload(); } },
      methods: {
        async reload() {
          try {
            this.rows = await BridgeAPI.list_releases();
            this.error = '';
          } catch (e) { this.error = e.message; }
        },
      },
};
