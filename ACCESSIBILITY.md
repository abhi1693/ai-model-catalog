# Web accessibility

The AI Model Catalog lets people find providers, compare prices, check capabilities and follow
retirement notices. You can browse model pages with JavaScript turned off. Search, filters, copy
controls and side-by-side comparisons need JavaScript.

## Report a barrier

[Open a bug report](https://github.com/abhi1693/ai-model-catalog/issues/new?template=bug_report.yml)
and mention accessibility in the title. Include the page URL, the task, the expected result and what
happened. Browser, device, zoom level and assistive technology details help reproduce a problem.
Remove personal information from screenshots and logs. Use the [security policy](SECURITY.md) for
sensitive reports.

## Testing

The browser suite uses Chromium to check keyboard navigation, focus return, accessible labels,
reduced motion, narrow layouts and selected pages without JavaScript. Testing at mobile widths
does not verify a physical device. Browser automation and Lighthouse scores alone cannot establish
conformance or screen reader support.

The [maintainer](https://github.com/abhi1693) can use the accessibility label to track reports.
Prioritize barriers that block a task without an accessible workaround.
