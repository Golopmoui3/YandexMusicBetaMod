// https://gist.github.com/0xdevalias/8c621c5d09d780b1d321bfdb86d67cdd#react-internals
// Поиск свойств в дереве react dom. Нужно для стабильного получения состояния плеера и прочих компонентов.

/**
 * Find the React Fiber node associated with a DOM element.
 * @param {HTMLElement} element - The DOM element to inspect.
 * @returns {Object|null} The Fiber node or null if not found.
 */
function findFiberNode(element) {
  const fiberKey = Object.keys(element).find((key) => key.startsWith("__reactFiber$"));
  return fiberKey ? element[fiberKey] : null;
}

/**
 * Traverse up the React Fiber tree to find the root Fiber node.
 * @param {Object} fiber - The starting Fiber node.
 * @returns {Object|null} The root Fiber node or null if not found.
 */
function getRootFiber(fiber) {
  let current = fiber;
  const visited = new Set();
  while (current?.return && !visited.has(current)) {
    visited.add(current);
    current = current.return;
  }
  return current || null;
}

/**
 * Traverse and inspect the React Fiber tree iteratively to avoid stack overflow or cycles.
 * @param {Object} fiber - The starting Fiber node.
 * @param {Function} isFoundCallback - A function to call for each Fiber node.
 * @param {number} depth - Starting depth.
 * @returns {any} The result if found, null otherwise.
 */
function traverseFiber(fiber, isFoundCallback, depth = 0) {
  if (!fiber) return null;

  const visited = new Set();
  const stack = [{ node: fiber, depth }];

  while (stack.length > 0) {
    const entry = stack.pop();
    const current = entry.node;
    if (!current || visited.has(current)) continue;
    visited.add(current);

    const result = isFoundCallback(current, entry.depth);
    if (result !== null && result !== undefined) return result;

    if (current.sibling && !visited.has(current.sibling)) {
      stack.push({ node: current.sibling, depth: entry.depth });
    }
    if (current.child && !visited.has(current.child)) {
      stack.push({ node: current.child, depth: entry.depth + 1 });
    }
  }

  return null;
}

export function searchProperty(element, property) {
  if (!element) throw "Element is not defined.";

  const fiberNode = findFiberNode(element);

  if (fiberNode) {
    const rootFiber = getRootFiber(fiberNode);

    // рекурсивный поиск до тех пор, пока функция поиска не найдет свойство
    const result = traverseFiber(rootFiber, (fiber, depth) => {
      if (fiber.memoizedProps && Object.prototype.hasOwnProperty.call(fiber.memoizedProps, property)) {
        return fiber.memoizedProps;
      }
      return null;
    });

    return result;
  } else {
    throw "Fiber node not found for the given element.";
  }
}
