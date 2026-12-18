/* global renderMathInElement */
/* Progressive enhancements for the static strategy paper.
 * Kept in an external file so a strict Content-Security-Policy without
 * 'unsafe-inline' does not block the print link or KaTeX rendering.
 */
(function () {
  var printLink = document.querySelector('[data-action="print"]');
  if (printLink) {
    printLink.addEventListener('click', function (event) {
      event.preventDefault();
      window.print();
    });
  }
  try {
    if (typeof renderMathInElement === 'function') {
      renderMathInElement(document.body, {
        delimiters: [
          { left: '\\[', right: '\\]', display: true },
          { left: '\\(', right: '\\)', display: false },
        ],
        throwOnError: false,
      });
    }
  } catch (error) {
    // A partial CDN failure should leave the paper readable as plain text,
    // and must not prevent the print link above from working.
    if (window.console && typeof console.warn === 'function') {
      console.warn('KaTeX rendering unavailable:', error);
    }
  }
})();
