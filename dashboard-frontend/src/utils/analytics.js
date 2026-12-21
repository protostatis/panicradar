export const GA_EVENTS = {
  CTA_CLICK: 'cta_click',
  COIN_SELECT: 'coin_select',
  TIME_RANGE_CHANGE: 'time_range_change',
  BLOG_ARTICLE_CLICK: 'blog_article_click',
  TELEGRAM_CLICK: 'telegram_click',
  NEWSLETTER_CLICK: 'newsletter_click',
  SOURCE_VIEW: 'source_view',
  NEWS_VIEW: 'news_view',
  NEWS_CTA_CLICK: 'news_cta_click',
  NEWS_SHARE_CLICK: 'news_share_click',
  GAME_PROMO_CLICK: 'game_promo_click',
  LEARN_VIEW: 'learn_view',
  LEARN_ARTICLE_CLICK: 'learn_article_click',
  SIGNAL_SHARE_CLICK: 'signal_share_click',
  HISTORY_RANGE_CHANGE: 'history_range_change',
  HISTORY_EXPORT: 'history_export',
  HISTORY_ALIGNMENT_TOGGLE: 'history_alignment_toggle',
  PORTFOLIO_MODEL_SWITCH: 'portfolio_model_switch',
  PORTFOLIO_REPLAY_CLICK: 'portfolio_replay_click',
  PORTFOLIO_AUDIT_TOGGLE: 'portfolio_audit_toggle',
  DASHBOARD_SHARE_CLICK: 'dashboard_share_click',
};

export function trackEvent(eventName, params = {}) {
  if (window.__PANICRADAR_ENABLE_ANALYTICS__ && typeof window.gtag === 'function') {
    window.gtag('event', eventName, params);
  }
}
