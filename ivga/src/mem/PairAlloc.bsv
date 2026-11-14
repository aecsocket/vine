import Heap::*;
import PageAlloc::*;
import FIFOF::*;
import BRAM::*;

typedef TSub#(PageShift, 1) PagePairOffsetWidth;

typedef struct {
    Bit#(PagePairOffsetWidth) value;
} PagePairOffset deriving (Bits, FShow, Eq, Ord);

function PagePairOffset pagePairOffset(Bit#(PagePairOffsetWidth) value);
    return PagePairOffset { value: value };
endfunction

function PairAddr pairAddrOf(PageId page, PagePairOffset pairOffset);
    let addr = pageIdToPairAddr(page).value + zeroExtend(pairOffset.value);
    return pairAddr(addr);
endfunction

PagePairOffset pagePairOffsetInvalid = pagePairOffset('1);

interface PairAlloc;
    method Action alloc;
    method ActionValue#(PairAddr) allocPair;

    method Action free(Addr addr);
endinterface

typedef struct {
    PagePairOffset used;
    PagePairOffset nextClean;
    PagePairOffset freeHead;
    PageId lastPage;
    Bit#(5) padding;
} Meta deriving (Bits, Eq);

typedef enum {
    Idle,
    AllocPage,
    AllocFreeHead
} State deriving (Bits, FShow);

module mkPairAlloc#(Heap heap, PageAlloc pages)(PairAlloc);
    Reg#(PageId) currentPage <- mkReg(pageIdInvalid);
    Reg#(PagePairOffset) nextClean <- mkReg(pagePairOffsetInvalid);
    Reg#(PagePairOffset) freeHead <- mkReg(pagePairOffsetInvalid);
    Reg#(State) state <- mkReg(Idle);
    FIFOF#(PairAddr) allocPairOut <- mkSizedFIFOF(4);

    rule allocPage (state == AllocPage);
        // just allocated a new page;
        // set it as current and return the first pair from it
        let newPage <- pages.allocPage;
        let baseAddr = pageIdToPairAddr(newPage);

        let meta = Meta {
            used: pagePairOffset(1),
            nextClean: pagePairOffset(1),
            freeHead: pagePairOffsetInvalid,
            lastPage: currentPage,
            padding: 0
        };
        let metaAddr = pairAddr(baseAddr.value + pairsInPage - 2);

        heap.even.portA.request.put(BRAMRequest {
            write: True,
            responseOnWrite: False,
            address: metaAddr,
            datain: word(pack(meta))
        });
        currentPage <= newPage;
        nextClean <= pagePairOffset(1);
        allocPairOut.enq(allocdPair);
        state <= Idle;
    endrule

    rule allocFreeHead (state == AllocFreeHead);
        let atFreeHead <- heap.even.portA.response.get;
        allocPairOut.enq(freeHead);

        // if this free head points to invalid,
        // then we've used all the pairs in this page.

        freeHead <= atFreeHead;
    endrule

    method Action alloc if (state == Idle);
        if (currentPage == pageIdInvalid || nextClean == pagePairOffsetInvalid) begin
            // no page allocated or we've used all pairs in this page;
            // allocate a page first
            pages.alloc;
            state <= AllocPage;
        end else if (freeHead != pagePairOffsetInvalid) begin
            // we have a page to alloc from, and pairs in the free list;
            // use those up first.
            // - pair returned to caller is this free head
            // - set free head to the item at heap[free head]
            heap.even.portA.request.put(BRAMRequest {
                write: False,
                responseOnWrite: False,
                address: pairAddrOf(currentPage, freeHead),
                datain: 0
            });
            satte <= AllocFreeHead;
        end
    endmethod

    method ActionValue#(PairAddr) allocPair;
        let pair = allocPairOut.first;
        allocPairOut.deq;
        return pair;
    endmethod

    method Action free(Addr);

    endmethod
endmodule
