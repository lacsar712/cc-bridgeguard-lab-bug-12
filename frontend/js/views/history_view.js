const BGHistoryView = {
  props: ["refreshKey"],
  data() {
    return { summary: null, rows: [], error: '', note: '', filter: '' };
  },
  computed: {
    frozen() {
      const c = (this.timeline && this.timeline.changes) || [];
      return c.filter(x => x.field_name === 'amount_frozen_ref');
    },
    contention() {
      const a = (this.timeline && this.timeline.audits) || [];
      return a.filter(x => (x.action || '').indexOf('duel_bug_lock_amt_after_mint') >= 0);
    },
  },
  template: `
    <section class="panel bridge-panel">
      <header class="panel-head">
        <h2>沿革审计</h2>
        <p class="hint">跨链桥铸赎守卫 · 沿革审计视图</p>
        <input class="filter" v-model="filter" placeholder="筛选关键字…" />
      </header>

      <details class="help-block">
        <summary>守卫台说明 · 沿革审计</summary>
        <p>本页用于观测跨链铸赎守卫台中的沿革审计数据。正式铸造凭证须先封存见证；赎回册回写须已开挑战期锁；原链释放在挑战满期且赎回册入账后方可执行。</p>
        <p>只读戳沿革：锁额只读戳（amount_frozen_ref）写回锁额正式栏时留沿革；争用败方以 duel_bug_lock_amt_after_mint 凭据留痕，可回看。</p>
        <ul>
          <li>域：其它垂类行业 / web3 跨链桥资产铸赎</li>
          <li>写路径互斥：正式拒写 vs 影子升正（须择一）</li>
          <li>空桩：终局性预言机桥、合规筛查桥返回 501</li>
        </ul>
      </details>
      <p v-if="error" class="err">{{ error }}</p>

      <h3>锁额只读戳沿革</h3>
      <ul class="dense" v-if="frozen.length">
        <li v-for="c in frozen" :key="c.id">
          lock_intents#{{ c.entity_id }} · 只读戳 → <span class="mono">{{ c.new_value || '—' }}</span>
          <span class="badge">{{ c.actor }}</span>
        </li>
      </ul>
      <p v-else class="hint">暂无只读戳沿革</p>

      <h3>争用凭据（duel_bug_lock_amt_after_mint）</h3>
      <ul class="dense" v-if="contention.length">
        <li v-for="a in contention" :key="a.id">{{ a.action }} · {{ a.target }} · <span class="mono">{{ a.detail }}</span></li>
      </ul>
      <p v-else class="hint">暂无争用凭据</p>

      <h3>审计</h3>
      <ul class="dense"><li v-for="a in (timeline ? timeline.audits : [])" :key="a.id">{{ a.action }} · {{ a.target }}</li></ul>
      <h3>沿革</h3>
      <ul class="dense"><li v-for="c in (timeline ? timeline.changes : [])" :key="c.id">{{ c.entity_type }}#{{ c.entity_id }}</li></ul>
    </section>
  `,
      data() { return { timeline: null, error: '' }; },
      async mounted() { await this.load(); },
      watch: { refreshKey() { this.load(); } },
      methods: {
        async load() {
          try {
            this.timeline = await BridgeAPI.timeline();
            this.error = '';
          } catch (e) { this.error = e.message; }
        },
      },
};
