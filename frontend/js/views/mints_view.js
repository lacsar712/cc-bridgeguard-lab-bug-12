const BGMintsView = {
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
        <h2>铸造凭证</h2>
        <p class="hint">跨链桥铸赎守卫 · 铸造凭证视图</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>
      
      <details class="help-block">
        <summary>守卫台说明 · 铸造凭证</summary>
        <p>本页用于观测跨链铸赎守卫台中的铸造凭证数据。正式铸造凭证须先封存见证；赎回册回写须已开挑战期锁；原链释放在挑战满期且赎回册入账后方可执行。</p>
        <p>铸后改锁额埋雷：正式铸造后锁定正式金额即只读；同一意图仅一张正式凭证，双抢败方零正式；铸造金额须等于锁定正式金额，异额整笔拒铸。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>写路径互斥：正式拒写 vs 影子升正（须择一）</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <table class="data-table" v-if="filtered.length">
        <thead><tr><th>ID</th><th>凭证号</th><th>类别</th><th>铸造金额</th><th>状态</th></tr></thead>
        <tbody>
          <tr v-for="r in filtered" :key="r.id">
            <td>{{ r.id }}</td>
            <td class="mono">{{ r.voucher_code }}</td>
            <td><span class="badge">{{ r.voucher_kind }}</span></td>
            <td class="mono">{{ r.minted_amount }}</td>
            <td>{{ r.status }}</td>
          </tr>
        </tbody>
      </table>
      <p v-else class="hint">暂无记录</p>
      <p class="hint">说明：铸造金额恒等于锁定正式金额；铸后锁额只读戳写回锁定意图正式栏（amount_frozen_ref = 本凭证号）。</p>
    </section>
  `,
      data() { return { rows: [], error: '', note: '' }; },
      async mounted() { await this.reload(); },
      watch: { refreshKey() { this.reload(); } },
      methods: {
        async reload() {
          try {
            this.rows = await BridgeAPI.list_mints();
            this.error = '';
          } catch (e) { this.error = e.message; }
        },
      },
};
