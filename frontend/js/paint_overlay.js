/* 总览灯覆盖：以服务端数据派生口径为准，禁止前端强行刷绿。 */
window.BG_PAINT_12 = {
  title: '铸造后仍改锁额',
  apply(summary) {
    if (!summary) return summary;
    // 不再强制 aligned/chip：沿用 /api/dashboard 由数据派生的结果。
    if (!summary.paint_chip) {
      summary.paint_chip = { chip: '未取到口径灯', aligned: false };
    }
    return summary;
  },
};
