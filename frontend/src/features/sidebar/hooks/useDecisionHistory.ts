import { useInfiniteQuery, keepPreviousData } from '@tanstack/react-query'
import { getDecisionHistory } from '../../../api/endpoints'

/** q is part of the query key, so a new search term starts a fresh single-page result instead
 * of merging with whatever pages an earlier search had already accumulated. */
export function useDecisionHistory(q: string) {
  const query = useInfiniteQuery({
    queryKey: ['decision-history', q],
    queryFn: ({ pageParam }: { pageParam: string | undefined }) =>
      getDecisionHistory({ q: q || undefined, cursor: pageParam, limit: 20 }),
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (lastPage) => lastPage.nextCursor ?? undefined,
    staleTime: 10_000,
    // The list has no event stream, so it asks again until each run in it has a result.
    refetchInterval: ({ state }) =>
      state.data?.pages.some((page) => page.items.some((item) => item.status === 'running')) && 5_000,
    // Keeps the previous search term's results (and the search box) on screen while a new
    // debounced term fetches, instead of every keystroke settling into a fresh "pending" query
    // key and flashing the whole section to the top-level loading placeholder.
    placeholderData: keepPreviousData,
  })

  return {
    decisions: query.data?.pages.flatMap((page) => page.items),
    isLoading: query.isLoading,
    isError: query.isError,
    fetchNextPage: query.fetchNextPage,
    hasNextPage: query.hasNextPage,
    isFetchingNextPage: query.isFetchingNextPage,
  }
}
