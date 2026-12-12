/* 全站共用：滚动渐显 + 年份 */
(() => {
  'use strict';

  const items = [...document.querySelectorAll('[data-reveal]')];
  if (!items.length) return;

  // 数据类页面优先保证内容可见：不做渐显，直接展示
  if (document.body.classList.contains('jd')) {
    items.forEach((el) => el.classList.add('is-visible'));
    return;
  }

  if (!('IntersectionObserver' in window)) {
    items.forEach((el) => el.classList.add('is-visible'));
    return;
  }

  const io = new IntersectionObserver((entries) => {
    for (const entry of entries) {
      if (!entry.isIntersecting) continue;
      entry.target.classList.add('is-visible');
      io.unobserve(entry.target);
    }
  }, { rootMargin: '0px 0px -10% 0px', threshold: 0.08 });

  items.forEach((el, i) => {
    el.style.setProperty('--reveal-delay', `${Math.min(i % 6, 5) * 70}ms`);
    io.observe(el);
  });

  // 兜底：4 秒后仍未触发的元素直接显示，避免任何情况下留白
  setTimeout(() => items.forEach((el) => el.classList.add('is-visible')), 4000);

  const year = document.querySelector('[data-year]');
  if (year) year.textContent = String(new Date().getFullYear());
})();
