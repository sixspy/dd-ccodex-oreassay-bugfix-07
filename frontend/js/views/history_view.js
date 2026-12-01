window.OAHistory = {
  props: ["refreshKey"],
  data() { return { timeline: null, err: "", tab: "changes" }; },
  watch: { refreshKey() { this.load(); } },
  async mounted() { await this.load(); },
  methods: {
    async load() {
      try { this.timeline = await OAApi.timeline(); this.err = ""; }
      catch (e) { this.err = e.message; }
    },
    fmtTs(ts) { if (!ts) return "—"; return new Date(ts * 1000).toLocaleString("zh-CN"); }
  },
  template: `
  <div class="view-history">
    <h2 class="section-title">变更与审计时间线</h2>
    <div class="msg err" v-if="err">{{ err }}</div>
    <div class="msg chain-banner" :class="timeline && timeline.void_gaps.length ? 'err' : 'ok'" v-if="timeline">
      <template v-if="timeline.void_gaps.length">证废缺链 {{ timeline.void_gaps.length }} 张：{{ timeline.void_gaps.map((g) => g.code).join('、') }}</template>
      <template v-else>证废审计齐套 · 作废均已留痕</template>
    </div>
    <div class="tabs" v-if="timeline">
      <button type="button" :class="{'active': tab==='changes'}" @click="tab='changes'">字段变更</button>
      <button type="button" :class="{'active': tab==='audits'}" @click="tab='audits'">审计动作</button>
      <button type="button" :class="{'active': tab==='voidgaps'}" @click="tab='voidgaps'" v-if="timeline.void_gaps.length">证废缺链</button>
    </div>
    <table class="data-table" v-show="timeline && tab==='changes'">
      <thead><tr><th>实体</th><th>字段</th><th>旧值</th><th>新值</th><th>操作者</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.changes) || []" :key="'c'+row.id">
          <td>{{ row.entity_type }}/{{ row.entity_id }}</td>
          <td>{{ row.field_name }}</td>
          <td>{{ row.old_value }}</td>
          <td>{{ row.new_value }}</td>
          <td>{{ row.actor }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <table class="data-table" v-show="timeline && tab==='audits'">
      <thead><tr><th>操作者</th><th>动作</th><th>目标</th><th>说明</th><th>时间</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.audits) || []" :key="'a'+row.id">
          <td>{{ row.actor }}</td>
          <td>{{ row.action }}</td>
          <td>{{ row.target }}</td>
          <td>{{ row.detail }}</td>
          <td>{{ fmtTs(row.created_at) }}</td>
        </tr>
      </tbody>
    </table>
    <table class="data-table" v-show="timeline && tab==='voidgaps' && timeline.void_gaps.length">
      <thead><tr><th>废证</th><th>样品</th><th>缺审计</th><th>缺证册</th><th>缺失表</th></tr></thead>
      <tbody>
        <tr v-for="row in (timeline && timeline.void_gaps) || []" :key="'g'+row.id" class="row-bad">
          <td>{{ row.code }}</td>
          <td>{{ row.sample_id }}</td>
          <td>{{ row.audit_rows }}</td>
          <td>{{ row.ledger_rows }}</td>
          <td>{{ row.missing.join('/') }}</td>
        </tr>
      </tbody>
    </table>
  </div>`
};
