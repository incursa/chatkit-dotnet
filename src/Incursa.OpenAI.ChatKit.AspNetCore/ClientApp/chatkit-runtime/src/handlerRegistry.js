function normalizeLookupPath(lookupPath, kind) {
  if (typeof lookupPath !== "string" || lookupPath.trim().length === 0) {
    throw new Error(`ChatKit ${kind} handlers lookup path is required.`);
  }

  const segments = lookupPath
    .trim()
    .split(".")
    .map((segment) => segment.trim())
    .filter((segment) => segment.length > 0);

  if (segments.length === 0) {
    throw new Error(`ChatKit ${kind} handlers lookup path is required.`);
  }

  if (segments[0] === "window" || segments[0] === "globalThis" || segments[0] === "self") {
    return segments.slice(1);
  }

  return segments;
}

export function getOptionalHandler(handlers, lookupPath, handlerName, kind) {
  if (!(handlerName in handlers) || handlers[handlerName] == null) {
    return undefined;
  }

  if (typeof handlers[handlerName] !== "function") {
    throw new Error(
      `ChatKit ${kind} handler '${handlerName}' in '${lookupPath}' must be a function.`
    );
  }

  return handlers[handlerName];
}

export function resolveHandlers(globalScope, lookupPath, kind) {
  const segments = normalizeLookupPath(lookupPath, kind);
  let current = globalScope;

  for (const segment of segments) {
    if (current == null || typeof current !== "object" || !(segment in current)) {
      throw new Error(`ChatKit ${kind} handlers '${lookupPath}' were not found on the page.`);
    }

    current = current[segment];
  }

  if (current == null || typeof current !== "object" || Array.isArray(current)) {
    throw new Error(`ChatKit ${kind} handlers '${lookupPath}' must resolve to an object map.`);
  }

  return current;
}
