//! Deterministic, panic-free page policy for the Rust aimdo replacement.
//!
//! The policy is independent of CUDA. A Windows adapter can map the transitions
//! to cuMemAddressReserve, cuMemCreate, cuMemMap, and cuMemUnmap after this
//! layer has admitted them.

use std::collections::{BTreeMap, VecDeque};

const MAX_VBAR_PAGES: usize = 1 << 20;

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum FaultResult { Resident, Loaded, OutOfMemory, InvalidRequest, CircuitOpen }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RetryPlan { pub attempt: u32, pub tile_size: u32, pub temporal_chunk: u32 }

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub struct RetryPolicy {
    pub max_retries: u32,
    pub tile_floor: u32,
    pub chunk_floor: u32,
    pub tile_divisor: u32,
    pub chunk_divisor: u32,
}

impl Default for RetryPolicy {
    fn default() -> Self { Self { max_retries: 3, tile_floor: 64, chunk_floor: 1, tile_divisor: 4, chunk_divisor: 4 } }
}

impl RetryPolicy {
    pub fn plan(&self, attempt: u32, tile_size: u32, temporal_chunk: u32) -> RetryPlan {
        let attempt = attempt.min(self.max_retries);
        let mut tile = tile_size.max(self.tile_floor);
        let mut chunk = temporal_chunk.max(self.chunk_floor);
        for _ in 0..attempt {
            tile = tile.saturating_mul(self.tile_divisor.saturating_sub(1)).checked_div(self.tile_divisor.max(1)).unwrap_or(self.tile_floor).max(self.tile_floor);
            chunk = chunk.saturating_mul(self.chunk_divisor.saturating_sub(1)).checked_div(self.chunk_divisor.max(1)).unwrap_or(self.chunk_floor).max(self.chunk_floor);
        }
        RetryPlan { attempt, tile_size: tile, temporal_chunk: chunk }
    }
}

#[derive(Clone, Copy, Debug, Default, PartialEq, Eq)]
pub struct ManagerStats {
    pub allocations: usize,
    pub used_pages: usize,
    pub budget_pages: usize,
    pub evictions: u64,
    pub faults: u64,
    pub oom_events: u64,
    pub circuit_open: bool,
}

#[derive(Clone, Debug)]
struct Allocation { pages: usize, resident: Vec<bool>, pinned: Vec<bool>, last_used: u64 }

#[derive(Debug)]
pub struct VramManager {
    page_bytes: u64,
    budget_pages: usize,
    used_pages: usize,
    clock: u64,
    next_id: u64,
    evictions: u64,
    faults: u64,
    oom_events: u64,
    oom_streak: u32,
    circuit_until: u64,
    circuit_threshold: u32,
    circuit_cooldown: u64,
    allocations: BTreeMap<u64, Allocation>,
    lru: VecDeque<(u64, usize, u64)>,
}

impl VramManager {
    pub fn new(budget_bytes: u64, page_bytes: u64) -> Self {
        let page_bytes = page_bytes.max(1);
        let budget_pages = usize::try_from(budget_bytes / page_bytes).unwrap_or(usize::MAX);
        Self { page_bytes, budget_pages, used_pages: 0, clock: 0, next_id: 1, evictions: 0, faults: 0, oom_events: 0, oom_streak: 0, circuit_until: 0, circuit_threshold: 3, circuit_cooldown: 8, allocations: BTreeMap::new(), lru: VecDeque::new() }
    }

    pub fn with_circuit_breaker(mut self, threshold: u32, cooldown_operations: u64) -> Self {
        self.circuit_threshold = threshold.max(1);
        self.circuit_cooldown = cooldown_operations.max(1);
        self
    }

    pub fn allocate(&mut self, bytes: u64) -> Option<u64> {
        let pages = bytes.saturating_add(self.page_bytes.saturating_sub(1)).checked_div(self.page_bytes)?;
        let pages = usize::try_from(pages.max(1)).ok()?;
        if pages > self.budget_pages.saturating_mul(4) || pages > MAX_VBAR_PAGES { return None; }
        let id = self.next_id;
        self.next_id = self.next_id.checked_add(1).unwrap_or(1);
        self.allocations.insert(id, Allocation { pages, resident: vec![false; pages], pinned: vec![false; pages], last_used: 0 });
        Some(id)
    }

    pub fn fault(&mut self, id: u64, first_page: usize, count: usize) -> FaultResult {
        self.faults = self.faults.saturating_add(1);
        self.clock = self.clock.saturating_add(1);
        if self.circuit_until > self.clock { return FaultResult::CircuitOpen; }
        if count == 0 { return FaultResult::Resident; }
        let Some(info) = self.allocations.get(&id) else { return FaultResult::InvalidRequest; };
        if first_page >= info.pages { return FaultResult::InvalidRequest; }
        let end = first_page.saturating_add(count).min(info.pages);
        let needed = (first_page..end).filter(|page| !info.resident[*page]).count();
        if needed == 0 { self.oom_streak = 0; return FaultResult::Resident; }
        let free = self.budget_pages.saturating_sub(self.used_pages);
        if needed > free { self.evict(needed - free); }
        if needed > self.budget_pages.saturating_sub(self.used_pages) {
            self.oom_events = self.oom_events.saturating_add(1);
            self.oom_streak = self.oom_streak.saturating_add(1);
            if self.oom_streak >= self.circuit_threshold { self.circuit_until = self.clock.saturating_add(self.circuit_cooldown); }
            return FaultResult::OutOfMemory;
        }
        self.oom_streak = 0;
        let stamp = self.clock;
        let Some(allocation) = self.allocations.get_mut(&id) else { return FaultResult::InvalidRequest; };
        let mut loaded = false;
        for page in first_page..end {
            if !allocation.resident[page] { allocation.resident[page] = true; self.used_pages = self.used_pages.saturating_add(1); loaded = true; }
            allocation.last_used = stamp;
            self.lru.push_back((id, page, stamp));
        }
        if loaded { FaultResult::Loaded } else { FaultResult::Resident }
    }

    pub fn pin(&mut self, id: u64, first_page: usize, count: usize) {
        if let Some(allocation) = self.allocations.get_mut(&id) { let end = first_page.saturating_add(count).min(allocation.pages); if first_page < end { for page in first_page..end { allocation.pinned[page] = true; } } }
    }

    pub fn unpin(&mut self, id: u64, first_page: usize, count: usize) {
        if let Some(allocation) = self.allocations.get_mut(&id) { let end = first_page.saturating_add(count).min(allocation.pages); if first_page < end { for page in first_page..end { allocation.pinned[page] = false; } } }
    }

    pub fn residency(&self, id: u64) -> Option<Vec<bool>> { self.allocations.get(&id).map(|allocation| allocation.resident.clone()) }
    pub fn used_pages(&self) -> usize { self.used_pages }
    pub fn reset_circuit(&mut self) { self.circuit_until = 0; self.oom_streak = 0; }
    pub fn stats(&self) -> ManagerStats { ManagerStats { allocations: self.allocations.len(), used_pages: self.used_pages, budget_pages: self.budget_pages, evictions: self.evictions, faults: self.faults, oom_events: self.oom_events, circuit_open: self.circuit_until > self.clock } }

    fn evict(&mut self, mut pages: usize) {
        while pages > 0 {
            let Some((id, page, stamp)) = self.lru.pop_front() else { break; };
            let Some(allocation) = self.allocations.get_mut(&id) else { continue; };
            if allocation.last_used > stamp || page >= allocation.pages || !allocation.resident[page] || allocation.pinned[page] { continue; }
            allocation.resident[page] = false;
            self.used_pages = self.used_pages.saturating_sub(1);
            self.evictions = self.evictions.saturating_add(1);
            pages -= 1;
        }
    }
}

/// Small C ABI used by the future Windows CUDA VMM adapter. Every entry point
/// converts a failure to a sentinel value and never lets Rust unwinding cross
/// the FFI boundary.
#[no_mangle]
pub extern "C" fn rust_aimdo_create(budget_bytes: u64, page_bytes: u64) -> *mut VramManager {
    Box::into_raw(Box::new(VramManager::new(budget_bytes, page_bytes)))
}

#[no_mangle]
pub unsafe extern "C" fn rust_aimdo_destroy(manager: *mut VramManager) {
    if !manager.is_null() { drop(Box::from_raw(manager)); }
}

#[no_mangle]
pub unsafe extern "C" fn rust_aimdo_allocate(manager: *mut VramManager, bytes: u64) -> u64 {
    if manager.is_null() { return 0; }
    (*manager).allocate(bytes).unwrap_or(0)
}

#[no_mangle]
pub unsafe extern "C" fn rust_aimdo_fault(manager: *mut VramManager, id: u64, first_page: usize, count: usize) -> u32 {
    if manager.is_null() { return 3; }
    match (*manager).fault(id, first_page, count) {
        FaultResult::Resident => 0,
        FaultResult::Loaded => 1,
        FaultResult::OutOfMemory => 2,
        FaultResult::InvalidRequest => 3,
        FaultResult::CircuitOpen => 4,
    }
}

#[no_mangle]
pub unsafe extern "C" fn rust_aimdo_pin(manager: *mut VramManager, id: u64, first_page: usize, count: usize) {
    if !manager.is_null() { (*manager).pin(id, first_page, count); }
}

#[no_mangle]
pub unsafe extern "C" fn rust_aimdo_unpin(manager: *mut VramManager, id: u64, first_page: usize, count: usize) {
    if !manager.is_null() { (*manager).unpin(id, first_page, count); }
}

#[no_mangle]
pub unsafe extern "C" fn rust_aimdo_used_pages(manager: *const VramManager) -> usize {
    if manager.is_null() { return 0; }
    (*manager).used_pages()
}

#[cfg(test)]
mod tests {
    use super::{FaultResult, RetryPolicy, VramManager};

    #[test]
    fn evicts_old_unpinned_pages_before_failing() {
        let mut manager = VramManager::new(2 * 32, 32);
        let first = manager.allocate(2 * 32).unwrap();
        let second = manager.allocate(32).unwrap();
        assert_eq!(manager.fault(first, 0, 2), FaultResult::Loaded);
        manager.unpin(first, 0, 2);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::Loaded);
        assert_eq!(manager.used_pages(), 2);
        assert_eq!(manager.residency(first).unwrap(), vec![false, true]);
    }

    #[test]
    fn pinned_pages_are_not_evicted() {
        let mut manager = VramManager::new(32, 32);
        let first = manager.allocate(32).unwrap();
        let second = manager.allocate(32).unwrap();
        assert_eq!(manager.fault(first, 0, 1), FaultResult::Loaded);
        manager.pin(first, 0, 1);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::OutOfMemory);
    }

    #[test]
    fn invalid_ranges_never_panic() {
        let mut manager = VramManager::new(32, 32);
        let id = manager.allocate(32).unwrap();
        assert_eq!(manager.fault(id, usize::MAX, usize::MAX), FaultResult::InvalidRequest);
        manager.pin(id, usize::MAX, usize::MAX);
        manager.unpin(id, usize::MAX, usize::MAX);
    }

    #[test]
    fn repeated_oom_opens_circuit() {
        let mut manager = VramManager::new(32, 32).with_circuit_breaker(2, 4);
        let first = manager.allocate(32).unwrap();
        let second = manager.allocate(32).unwrap();
        manager.fault(first, 0, 1);
        manager.pin(first, 0, 1);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::OutOfMemory);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::OutOfMemory);
        assert_eq!(manager.fault(second, 0, 1), FaultResult::CircuitOpen);
        assert!(manager.stats().circuit_open);
        manager.reset_circuit();
        assert!(!manager.stats().circuit_open);
    }

    #[test]
    fn retry_policy_is_monotonic_and_bounded() {
        let policy = RetryPolicy::default();
        let a = policy.plan(0, 256, 4);
        let b = policy.plan(1, 256, 4);
        let c = policy.plan(99, 256, 4);
        assert!(b.tile_size <= a.tile_size && b.temporal_chunk <= a.temporal_chunk);
        assert!(c.tile_size >= policy.tile_floor && c.temporal_chunk >= policy.chunk_floor);
    }
}
