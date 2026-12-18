/* global renderMathInElement */
/* Progressive enhancements for the static strategy paper.
 * Kept in an external file so a strict Content-Security-Policy without
 * 'unsafe-inline' does not block the print link or KaTeX rendering.
 */
(function () {
  if (typeof renderMathInElement === 'function') {
    renderMathInElement(document.body, {
      delimiters: [
        { left: '\\[', right: '\\]', display: true },
        { left: '\\(', right: '\\)', display: false },
      ],
      throwOnError: false,
    });
  }
  var printLink = document.querySelector('[data-action="print"]');
  if (printLink) {
    printLink.addEventListener('click', function (event) {
      event.preventDefault();
      window.print();
    });
  }
})();
