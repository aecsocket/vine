# Architecture

This is a 64-bit machine (`Word` is 64 bits).

## Memory

Memory is managed by the hardware, not by the OS. The addressable memory space is `2^45` _words_ (not bytes); that's `2^45 * 8 = 2^48` bytes. Memory is addressed by word, using the `Addr` (45-bit) type.

### Pages

The first layer of memory allocation is the `PageAlloc`. Memory is split into _pages_, each of `2^5 = 32` _words_. Pages are indexed by the `PageId` type. So in practice, an `Addr` looks like this:

```
0xAAAA..AAAA 00000
  ^^^^^^^^^^ ^^^^^
  page ID    offset in the page
  `PageId`   `PageOffset`
```

The page allocator uses a bump allocator for "clean" pages (have never been allocated before), and a free linked list for reallocating previously freed pages.

Different subsystems may use the page allocator to reserve some global memory for themselves.

### Pairs

The first subsystem to use the page allocator is `PairAlloc`, which allocates _pairs of ports_ (each port is 1 word -> we allocate 2 words, used as 2 pairs). The pair allocator takes pages, and hands out pairs in that page. It's split into 2 main parts:
- allocating and freeing _pages_
- allocating and freeing _pairs_ in a _page_

Both parts have their own empty markers and free lists.

When performing an allocation:
- If we've previously freed a pair from a page, we consume the free list of that page.
- If we have a current page, but no free pairs, and we still have clean space to allocate 1 pair, we bump allocate and return that pair.
- If our current page is full, or we haven't allocated a page yet, then we need to allocate a new page. We request a page from the allocator, then use the last 2 words in that page to store some metadata (see below).

When freeing, keep in mind that we allocate _pairs_ at a time, so 2 words per alloc op. When we free, we only free _one_ of those addresses at a time. We mostly follow the IVM here: when we free an address, we store a tombstone `0b111...000` word in there (this word is a special port with an invalid tag). Then, after we've freed, we check if the _other_ word in this pair has also been freed. If it has, then we know both words in the pair have been freed, and we return the `PairAddr` to the free list of this page.

We also keep track of how many pairs are currently allocated in each page. When we free a pair, we also subtract the counter of pairs allocated in that page. If that reaches 0, we return that page to the page allocator (free it).

About the metadata per page: we have to store two pieces of metadata about each page. This metadata is stored in the last 2 words of the page, at `heap[pageIdToAddr(pageId) + (1 << PageShift) - 2]`:
- `PageOffset allocCount`
- `PageOffset freeHead`
