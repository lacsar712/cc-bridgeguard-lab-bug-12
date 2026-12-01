const BGIntentsView = {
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
        <h2>锁定意图</h2>
        <p class="hint">跨链桥铸赎守卫 · 锁定意图视图</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 锁定意图</summary>
        <p>本页用于观测跨链铸赎守卫台中的锁定意图数据。正式铸造凭证须先封存见证；赎回册回写须已开挑战期锁；原链释放在挑战满期且赎回册入账后方可执行。</p>
        <p>锁额只读口径：铸造后锁定正式金额即只读，禁释后改额；改锁额整笔拒写、正式金额区零改。禁滑杆救绿、禁止只改输入框禁用样式。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>写路径互斥：正式拒写 vs 影子升正（须择一）</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <table class="data-table" v-if="filtered.length">
        <thead>
          <tr>
            <th>ID</th>
            <th>意图号</th>
            <th>锁定正式金额</th>
            <th>状态</th>
            <th>锁额只读</th>
            <th>只读戳</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.id">
            <td>{{ r.id }}</td>
            <td class="mono">{{ r.intent_code }}</td>
            <td class="mono">{{ r.amount_wei }}</td>
            <td>{{ r.status }}</td>
            <td>
              <span v-if="r.amount_readonly" class="badge">只读 · 铸后锁定</span>
              <span v-else class="badge">可改（未铸）</span>
            </td>
            <td class="mono">{{ r.amount_frozen_ref || '—' }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无记录</p>
      <p class="hint">说明：本页只读展示锁定正式金额与只读戳；改额动作须由后端整笔拒写，页上不以禁用输入框冒充只读。</p>
    </section>
  `,
      data() { return { rows: [], error: '', note: '' }; },
      async mounted() { await this.reload(); },
      watch: { refreshKey() { this.reload(); } },
      methods: {
        async reload() {
          try {
            this.rows = await BridgeAPI.list_intents();
            this.error = '';
          } catch (e) { this.error = e.message; }
        },
      },
};
