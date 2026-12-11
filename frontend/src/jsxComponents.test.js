import assert from "node:assert/strict";
import fs from "node:fs";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import babelParser from "@babel/parser";

const repoRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const parse = babelParser.parse;

function walk(node, visit) {
  if (!node || typeof node !== "object") return;
  if (typeof node.type === "string") visit(node);
  for (const key of Object.keys(node)) {
    if (key === "loc" || key === "start" || key === "end" || key === "range" || key === "leadingComments" || key === "trailingComments" || key === "innerComments") continue;
    const child = node[key];
    if (Array.isArray(child)) {
      for (const item of child) walk(item, visit);
    } else if (child && typeof child.type === "string") {
      walk(child, visit);
    }
  }
}

function jsxObjectName(name) {
  let node = name;
  while (node && node.type === "JSXMemberExpression") node = node.object;
  if (node && node.type === "JSXIdentifier") return node.name;
  return "";
}

// JSX component tags in one file, and whether that file defines or imports them.
// A different case does not count: function newsBlock does not define <NewsBlock />.
export function missingJsxComponents(source) {
  let ast;
  try {
    ast = parse(source, {
      sourceType: "module",
      plugins: ["jsx"],
    });
  } catch (err) {
    return [`parse error: ${err.message}`];
  }
  const defined = new Set();
  const tags = [];
  walk(ast, (node) => {
    if ((node.type === "FunctionDeclaration" || node.type === "ClassDeclaration") && node.id && node.id.name) {
      defined.add(node.id.name);
    } else if (node.type === "VariableDeclarator" && node.id && node.id.type === "Identifier") {
      defined.add(node.id.name);
    } else if (
      (node.type === "ImportDefaultSpecifier"
        || node.type === "ImportSpecifier"
        || node.type === "ImportNamespaceSpecifier")
      && node.local
      && node.local.name
    ) {
      defined.add(node.local.name);
    } else if (node.type === "JSXOpeningElement") {
      const name = jsxObjectName(node.name);
      if (/^[A-Z]/.test(name) && !tags.includes(name)) tags.push(name);
    }
  });
  return tags.filter((tag) => !defined.has(tag));
}

function sourceFiles() {
  const frontendDir = path.join(repoRoot, "frontend/src");
  const mobileDir = path.join(repoRoot, "mobile");
  const jsx = fs.readdirSync(frontendDir)
    .filter((name) => name.endsWith(".jsx"))
    .map((name) => path.join(frontendDir, name));
  const phone = fs.readdirSync(mobileDir)
    .filter((name) => name.endsWith(".js"))
    .map((name) => path.join(mobileDir, name));
  return [...jsx, ...phone];
}

test("every JSX component tag in the web and iPhone apps is defined or imported", () => {
  const failures = [];
  for (const file of sourceFiles()) {
    const missing = missingJsxComponents(fs.readFileSync(file, "utf8"));
    if (missing.length > 0) {
      failures.push(`${path.relative(repoRoot, file)}: ${missing.join(", ")}`);
    }
  }
  assert.deepEqual(failures, []);
});

test("a lowercase newsBlock function does not define the <NewsBlock /> tag", () => {
  const buggy = `
function newsBlock() {
  return null;
}
export function Screen() {
  return <NewsBlock />;
}
`;
  assert.deepEqual(missingJsxComponents(buggy), ["NewsBlock"]);

  const fixed = buggy.replace("function newsBlock(", "function NewsBlock(");
  assert.deepEqual(missingJsxComponents(fixed), []);

  const imported = `
import NewsBlock from "./NewsBlock";
export function Screen() {
  return <NewsBlock card={card} />;
}
`;
  assert.deepEqual(missingJsxComponents(imported), []);

  const alias = `
import { newsBlock as NewsBlock } from "./NewsBlock";
export function Screen() {
  return <NewsBlock />;
}
`;
  assert.deepEqual(missingJsxComponents(alias), []);

  for (const relative of ["mobile/App.js", "frontend/src/App.jsx"]) {
    const source = fs.readFileSync(path.join(repoRoot, relative), "utf8");
    assert.match(source, /function NewsBlock\(/);
    assert.match(source, /<NewsBlock\b/);
    assert.deepEqual(missingJsxComponents(source), []);
    const broken = source.replace("function NewsBlock(", "function newsBlock(");
    assert.deepEqual(missingJsxComponents(broken), ["NewsBlock"], relative);
  }
});
